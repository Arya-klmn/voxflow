"""Run online mode without downloading local model weights or exposing API keys to the browser."""
import os
import sys
import getpass
import socket
import threading
import runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))
with socket.socket() as sock:
    if sock.connect_ex(('127.0.0.1',8000))==0:
        sys.exit('Port 8000 is in use. Stop the previous VoxFlow server first (Ctrl+C).')
print('ONLINE MODE: audio and text are sent to Sarvam AI. Internet and API credits are required.')
key=os.environ.get('SARVAM_API_KEY','').strip() or getpass.getpass('Paste your Sarvam API key (hidden), then press Enter: ').strip()
if not key: sys.exit('No API key supplied. Use START_VOXFLOW.bat for offline mode.')
os.environ['SARVAM_API_KEY']=key
os.environ['VOXFLOW_PROVIDER']='sarvam'
os.environ.setdefault('PRELOAD_MODELS','false')
import uvicorn
threading.Thread(target=lambda:runpy.run_path(str(ROOT/'scripts/open_browser.py')),daemon=True).start()
uvicorn.run('app.main:app',host='127.0.0.1',port=8000)
