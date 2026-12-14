from pathlib import Path

source = Path("server_v3.py").read_text()
s = source

# Add secure OpenRouter configuration
s = s.replace(
    'CACTUS="http://127.0.0.1:8080"',
    'CACTUS="http://127.0.0.1:8080"\nOPENROUTER="https://openrouter.ai/api/v1/chat/completions"\nKEY_FILE=os.path.expanduser("~/.config/local-ai-assistant/openrouter.key")'
)

# Add OpenRouter request function
marker = 'def is_shopping_request(m):'
assert s.count(marker) == 1

openrouter_function = '''
def openrouter_reply(cid):
    if not os.path.isfile(KEY_FILE):
        raise Exception("OpenRouter API key file not found")
    with open(KEY_FILE, "r") as f:
        key=f.read().strip()
    if not key:
        raise Exception("OpenRouter API key is empty")

    msgs=[{"role":"system","content":"You are a friendly, helpful personal assistant. Answer clearly and simply. Never claim an action was completed unless it was."}]
    for m in history(cid)[-12:]:
        msgs.append({"role":m["role"],"content":m["content"]})

    payload={
        "model":"openrouter/auto",
        "messages":msgs,
        "temperature":0.7,
        "max_tokens":500
    }
    req=Request(
        OPENROUTER,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization":"Bearer "+key,
            "Content-Type":"application/json",
            "HTTP-Referer":"http://127.0.0.1:8000",
            "X-Title":"My Local AI Assistant"
        }
    )
    with urlopen(req,timeout=90) as r:
        data=json.loads(r.read())
    return data["choices"][0]["message"]["content"].strip()

'''
s = s.replace(marker, openrouter_function + marker)

# Replace process function with mode-aware routing
start = s.index('def process(cid,message):')
end = s.index(chr(10) + 'PAGE=r"""', start)

new_process = '''
def process(cid,message,mode="auto"):
    message=message.strip()
    if not message:
        raise Exception("Please enter a message")
    if mode not in ("auto","online","offline"):
        mode="auto"

    save(cid,"user",message)

    if is_shopping_request(message):
        answer=cactus_shopping(message)
        provider="Cactus · Offline"
    elif mode=="offline":
        answer=qwen_reply(cid)
        provider="Qwen · Offline"
    elif mode=="online":
        answer=openrouter_reply(cid)
        provider="OpenRouter · Online"
    else:
        try:
            answer=openrouter_reply(cid)
            provider="OpenRouter · Online"
        except Exception as online_error:
            try:
                answer=qwen_reply(cid)
                provider="Qwen · Offline fallback"
            except Exception as offline_error:
                raise Exception("Online failed: "+str(online_error)+"; Offline failed: "+str(offline_error))

    save(cid,"assistant",answer)
    return {
        "message":answer,
        "shopping_list":shopping_items(),
        "provider":provider
    }
'''

s = s[:start] + new_process + s[end:]

# Add mode selector to existing header
old = '<span class="muted">OFFLINE ASSISTANT</span>'
new = '''<select id="mode" aria-label="AI mode">
<option value="auto">Auto</option>
<option value="online">Online</option>
<option value="offline">Offline</option>
</select>'''
assert s.count(old) == 1
s = s.replace(old, new)

# Style the mode selector
s = s.replace(
    'button{border:0;border-radius:10px;',
    'select{background:#26364c;color:white;border:1px solid #52647b;border-radius:9px;padding:9px;font-size:14px}button{border:0;border-radius:10px;'
)

# Add mode to chat request and show actual provider
old = 'body:JSON.stringify({input:message,conversation_id:cid})'
new = 'body:JSON.stringify({input:message,conversation_id:cid,mode:$("mode").value})'
assert s.count(old) == 1
s = s.replace(old, new)

old = "bubble(d.message,'ai');await refreshList();await loadChats()"
new = "bubble(d.message,'ai');$('status').textContent='● '+(d.provider||'Ready');await refreshList();await loadChats()"
assert s.count(old) == 1
s = s.replace(old, new)

# Add status endpoint
old = 'elif self.path=="/api/list":self.send_json({"items":shopping_items()})'
new = '''elif self.path=="/api/status":
            self.send_json({"openrouter_key":os.path.isfile(KEY_FILE) and os.path.getsize(KEY_FILE)>0,"qwen":"local","cactus":"local"})
        elif self.path=="/api/list":self.send_json({"items":shopping_items()})'''
assert s.count(old) == 1
s = s.replace(old, new)

Path("server_v4.py").write_text(s)
print("Created server_v4.py")
