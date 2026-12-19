@echo off
setlocal
cd /d D:\bookleaf_ai
if /i not "%~1"=="send" (
 echo Preview only. Run with send to create one demo FAQ lead and conversation through n8n.
 exit /b 0
)
".venv\Scripts\python.exe" -B -c "import httpx,uuid;from config import settings; email='demo.neha.'+uuid.uuid4().hex[:6]+'@example.com';print(email);r=httpx.post('http://127.0.0.1:5678/webhook/bookleaf-intake',headers={'X-Webhook-Secret':settings.webhook_secret},json={'name':'Neha Iyer DEMO','email':email,'message':'Do you provide an ISBN?'},timeout=120);print('HTTP',r.status_code);r.raise_for_status();d=r.json();print({k:d.get(k) for k in ('intent','response','latency_ms','lead_id')})"
