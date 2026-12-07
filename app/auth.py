"""Same-origin, database-backed opaque sessions. No secrets are sent to JavaScript."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from .database import SessionLocal
from .models import Account, LoginSession

COOKIE = 'voxflow_session'
SESSION_SECONDS = 24 * 3600  # short-lived login, renewed by signing in
ITERATIONS = 600_000


class AuthRoute(APIRoute):
    """Do not return submitted credential values in validation errors."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handle_auth_request(request: Request):
            try:
                return await handle(request)
            except RequestValidationError:
                # FastAPI's default validation details may contain rejected
                # input (including nested fields or the whole body).
                return JSONResponse(
                    {'detail': 'Check the fields and try again.'},
                    status_code=422,
                )

        return handle_auth_request


router = APIRouter(prefix='/api/auth', tags=['account'], route_class=AuthRoute)


class Limiter:
    """Bounded, process-local fixed-window rate limiter; run one worker."""
    def __init__(self):
        self.lock = threading.Lock()
        self.windows = OrderedDict()
    def allow(self, key, limit, seconds):
        now = time.monotonic()
        with self.lock:
            start, count = self.windows.get(key, (now, 0))
            if now-start >= seconds: start, count = now, 0
            if count >= limit: return False
            self.windows[key] = (start, count+1)
            self.windows.move_to_end(key)
            while len(self.windows)>10000: self.windows.popitem(last=False)
            return True


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return f'{salt}${digest}'

_DUMMY = hash_password('not-a-real-password')

def verify_password(password, encoded):
    try:
        return hmac.compare_digest(hash_password(password, encoded.split('$')[0]), encoded)
    except (ValueError, TypeError):
        return False

def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def account_for_token(token):
    if not token or len(token)>128: return None
    with SessionLocal() as db:
        session = db.get(LoginSession, token_digest(token))
        if not session or session.expires_at <= datetime.now(timezone.utc): return None
        return db.get(Account, session.account_id)

def same_origin(request):
    if request.headers.get('sec-fetch-site') == 'cross-site': return False
    origin = request.headers.get('origin')
    if not origin: return True # CLI clients; browser cross-origin POSTs send Origin
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    expected_scheme = 'http' if local_request(request) else 'https'
    return parsed.scheme == expected_scheme and parsed.netloc.lower() == request.headers.get('host','').lower()

def local_request(request):
    if os.getenv('VOXFLOW_PUBLIC', '').lower() in ('1','true','yes') or os.getenv('RENDER') or os.getenv('RAILWAY_ENVIRONMENT'): return False
    if request.url.scheme != 'http': return False
    host = request.headers.get('host','').lower().split(':')[0]
    return ((host in ('localhost','127.0.0.1') or (host == 'testserver' and request.client and request.client.host == 'testclient')) and request.client is not None
            and request.client.host in ('127.0.0.1','::1','testclient')
            and not request.headers.get('x-forwarded-for') and not request.headers.get('forwarded'))

def registration_policy(request):
    # Public signup is opt-in. It never bypasses login or changes ownership.
    if os.getenv('VOXFLOW_OPEN_SIGNUP', '').strip().lower() in ('1', 'true', 'yes'):
        return True, False
    has_invite = bool(os.getenv('VOXFLOW_INVITE_CODE', '').strip())
    return has_invite or local_request(request), has_invite or not local_request(request)

class Credentials(BaseModel):
    email: str = Field(min_length=3,max_length=254)
    password: str = Field(min_length=1,max_length=128)
    invite_code: str = Field(default='',max_length=256)

class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1,max_length=128)
    new_password: str = Field(min_length=12,max_length=128)


def email_value(email):
    email = email.strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
        raise HTTPException(422,'Enter a valid email address.')
    return email

def issue_session(request, db, user):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    previous = request.cookies.get(COOKIE)
    if previous: db.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(previous)))
    # Limit concurrent sessions; signing in on additional devices revokes older sessions.
    existing=db.scalars(select(LoginSession).where(LoginSession.account_id==user.id).order_by(LoginSession.expires_at.desc())).all()
    for old in existing[4:]: db.delete(old)
    db.add(LoginSession(token_hash=token_digest(token),account_id=user.id,expires_at=now+timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response = JSONResponse({'email':user.email})
    response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,httponly=True,secure=not local_request(request),samesite='lax',path='/')
    return response

def throttle(request, email):
    ip = request.client.host if request.client else 'unknown'
    limiter = request.app.state.auth_limiter
    if not limiter.allow(('ip',ip),30,300) or not limiter.allow(('email',email),8,300):
        raise HTTPException(429,'Too many attempts. Try again in a few minutes.')

@router.get('/options')
def options(request: Request):
    registration_open, invite_required = registration_policy(request)
    return {'invite_required': invite_required, 'registration_open': registration_open}

@router.post('/register',status_code=201)
def register(body: Credentials, request: Request):
    email = email_value(body.email)
    throttle(request,email)
    invite = os.getenv('VOXFLOW_INVITE_CODE','').strip()
    registration_open, invite_required = registration_policy(request)
    if not registration_open or (invite_required and not hmac.compare_digest(invite.encode(),body.invite_code.encode())):
        raise HTTPException(403,'Registration requires a valid invitation code.')
    if len(body.password)<12: raise HTTPException(422,'Use at least 12 characters for your password.')
    if len(body.password.encode('utf-8'))>256: raise HTTPException(422,'Password is too long.')
    with SessionLocal() as db:
        user=Account(email=email,password_hash=hash_password(body.password))
        db.add(user)
        try: db.flush()
        except IntegrityError:
            db.rollback(); raise HTTPException(409,'Could not create account. Try signing in.')
        result=issue_session(request,db,user); result.status_code=201; return result

@router.post('/login')
def login(body: Credentials, request: Request):
    email=email_value(body.email); throttle(request,email)
    with SessionLocal() as db:
        user=db.scalar(select(Account).where(Account.email==email))
        valid=verify_password(body.password,user.password_hash if user else _DUMMY)
        if not user or not valid: raise HTTPException(401,'Email or password is incorrect.')
        return issue_session(request,db,user)

@router.post('/change-password')
def change_password(body: PasswordChange, request: Request):
    # A password change invalidates every existing session, including other devices.
    if not same_origin(request):
        raise HTTPException(403,'Cross-origin request rejected.')
    account_id=request.state.account.id
    if not request.app.state.auth_limiter.allow(('password-change',account_id),5,3600):
        raise HTTPException(429,'Too many password-change attempts.')
    if len(body.new_password.encode('utf-8'))>256:
        raise HTTPException(422,'Password is too long.')
    with SessionLocal() as db:
        user=db.get(Account,account_id)
        if user is None or not verify_password(body.current_password,user.password_hash):
            raise HTTPException(401,'Current password is incorrect.')
        if hmac.compare_digest(body.current_password.encode(),body.new_password.encode()):
            raise HTTPException(422,'Choose a different password.')
        user.password_hash=hash_password(body.new_password)
        db.execute(delete(LoginSession).where(LoginSession.account_id==account_id))
        db.commit()
    response=JSONResponse({'ok':True,'message':'Password updated. Sign in again.'})
    response.delete_cookie(COOKIE,path='/',httponly=True,samesite='lax',secure=not local_request(request))
    return response

@router.post('/logout-all')
def logout_all(request: Request):
    with SessionLocal() as db:
        db.execute(delete(LoginSession).where(LoginSession.account_id==request.state.account.id))
        db.commit()
    response=JSONResponse({'ok':True})
    response.delete_cookie(COOKIE,path='/',httponly=True,samesite='lax',secure=not local_request(request))
    return response

@router.get('/me')
def me(request: Request):
    return {'email':request.state.account.email}

@router.post('/logout')
def logout(request: Request):
    token=request.cookies.get(COOKIE)
    if token:
        with SessionLocal() as db:
            db.execute(delete(LoginSession).where(LoginSession.token_hash==token_digest(token))); db.commit()
    response=JSONResponse({'ok':True}); response.delete_cookie(COOKIE,path='/',httponly=True,samesite='lax',secure=not local_request(request)); return response

def _api_cache_headers(path, response):
    if path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    if path.startswith('/api/auth/'):
        response.headers['Pragma'] = 'no-cache'
    return response


async def auth_http(request, call_next):
    from starlette.concurrency import run_in_threadpool
    path = request.url.path

    def reject(detail, status_code):
        return _api_cache_headers(path, JSONResponse({'detail': detail}, status_code=status_code))

    if request.method not in ('GET', 'HEAD', 'OPTIONS') and not same_origin(request):
        return reject('Cross-origin request rejected.', 403)
    public = path in ('/api/auth/options', '/api/auth/login', '/api/auth/register', '/api/auth/logout')
    if path.startswith('/api/') and not public:
        account = await run_in_threadpool(account_for_token, request.cookies.get(COOKIE))
        if account is None:
            return reject('Sign in to continue.', 401)
        request.state.account = account
        if path == '/api/translate' and not request.app.state.auth_limiter.allow(('translate', account.id), 30, 60):
            return reject('Translation request limit reached. Try again shortly.', 429)
    return _api_cache_headers(path, await call_next(request))
