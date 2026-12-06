const $=id=>document.getElementById(id);
let registering=false, options={registration_open:false,invite_required:true};
function render(){
  $('form-title').textContent=registering?'Create your workspace.':'Welcome back.';
  $('form-description').textContent=registering?'Use your email and a password of at least 12 characters.':'Sign in to access your recordings.';
  $('password').autocomplete=registering?'new-password':'current-password';
  $('password').minLength=registering?12:1;
  $('invite-wrap').hidden=!(registering&&options.invite_required);
  $('invite').required=registering&&options.invite_required;
  $('submit').textContent=registering?'Create account':'Sign in';
  $('switch-label').textContent=registering?'Already have an account?':'New to VoxFlow?';
  $('switch').textContent=registering?'Sign in':'Create an account';
  $('switch-wrap').hidden=!options.registration_open;
  $('error').textContent='';
}
$('switch').addEventListener('click',()=>{registering=!registering;render();});
$('auth-form').addEventListener('submit',async e=>{
  e.preventDefault();$('submit').disabled=true;$('error').textContent='';
  try{
    const res=await fetch('/api/auth/'+(registering?'register':'login'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:$('email').value,password:$('password').value,invite_code:registering?$('invite').value:''})});
    const data=await res.json();if(!res.ok)throw new Error(typeof data.detail==='string'?data.detail:'Check your email and password.');
    location.replace('/#/overview');
  }catch(err){$('error').textContent=err.message||'Unable to reach VoxFlow.';}
  finally{$('submit').disabled=false;}
});
(async()=>{try{const me=await fetch('/api/auth/me');if(me.ok){location.replace('/');return;}const r=await fetch('/api/auth/options');if(r.ok){options=await r.json();render();}}catch{$('error').textContent='Cannot reach server. Try refreshing.';}})();
