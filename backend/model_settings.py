"""Local model overrides. Owner-only API writes, server startup reads; never returns secrets."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

PATH=Path(__file__).parent/'private'/'model-settings.json'
PROVIDERS={'bailian':('DASHSCOPE_API_KEY','BAILIAN_MODEL'),'deepseek':('DEEPSEEK_API_KEY','DEEPSEEK_MODEL'),'openai':('OPENAI_API_KEY','OPENAI_MODEL')}


def read():
    if not PATH.exists(): return {}
    return json.loads(PATH.read_text(encoding='utf-8'))


def apply():
    data=read()
    if not data:return
    for key,_ in PROVIDERS.values():os.environ.pop(key,None)
    key,model=PROVIDERS[data['provider']]
    os.environ[key]=data['api_key']
    os.environ[model]=data['model']
    if data['provider']=='openai': os.environ['OPENAI_BASE_URL']=data['base_url']


def save(data):
    provider=data.get('provider'); model=str(data.get('model','')).strip(); api_key=str(data.get('api_key','')).strip()
    if provider not in PROVIDERS or not model or len(model)>100: raise ValueError('请选择服务并填写模型名称')
    if not api_key:
        previous=read()
        api_key=previous.get('api_key','') if previous.get('provider')==provider else os.getenv(PROVIDERS[provider][0],'')
    if not api_key or len(api_key)>1000 or any(x in api_key for x in ('\n','\r')): raise ValueError('请填写有效 API Key')
    base_url=str(data.get('base_url','')).strip().rstrip('/') if provider=='openai' else ''
    if provider=='openai':
        u=urlparse(base_url)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment: raise ValueError('请输入有效 API 地址，不要在 URL 中携带密钥')
        if u.scheme=='http' and u.hostname not in ('127.0.0.1','localhost','::1'): raise ValueError('远程模型地址必须使用 HTTPS')
    PATH.parent.mkdir(mode=0o700,exist_ok=True)
    temporary=PATH.with_suffix('.tmp')
    fd=os.open(str(temporary),os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump({'provider':provider,'model':model,'api_key':api_key,'base_url':base_url},f)
    os.replace(temporary,PATH)
    return {'provider':provider,'model':model,'base_url':base_url,'restart_required':True}
