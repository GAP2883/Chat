from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import Request, urlopen
import json, sqlite3, os, re, html

DB=os.path.expanduser("~/cactus-android/webapp/assistant.db")
QWEN="http://127.0.0.1:8081"
CACTUS="http://127.0.0.1:8080"
OPENROUTER="https://openrouter.ai/api/v1/chat/completions"
KEY_FILE=os.path.expanduser("~/.config/local-ai-assistant/openrouter.key")

def db():
    c=sqlite3.connect(DB)
    c.row_factory=sqlite3.Row
    return c

def initialize():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS conversations(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT 'New Chat',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL, content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS shopping(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item TEXT NOT NULL UNIQUE COLLATE NOCASE,
            quantity REAL NOT NULL, unit TEXT NOT NULL)""")
        cols=[r["name"] for r in c.execute("PRAGMA table_info(messages)")]
        if "conversation_id" not in cols:
            c.execute("ALTER TABLE messages ADD COLUMN conversation_id INTEGER")
        row=c.execute("SELECT id FROM conversations ORDER BY id LIMIT 1").fetchone()
        if not row:
            c.execute("INSERT INTO conversations(title) VALUES('Previous conversations')")
            row=c.execute("SELECT id FROM conversations ORDER BY id LIMIT 1").fetchone()
        c.execute("UPDATE messages SET conversation_id=? WHERE conversation_id IS NULL",(row["id"],))

def conversations():
    with db() as c:
        rows=c.execute("""SELECT c.id,c.title,c.created_at,
        (SELECT content FROM messages m WHERE m.conversation_id=c.id ORDER BY m.id DESC LIMIT 1) last_message
        FROM conversations c ORDER BY c.id DESC""").fetchall()
    return [dict(x) for x in rows]

def history(cid):
    with db() as c:
        rows=c.execute("SELECT id,role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id",(cid,)).fetchall()
    return [dict(x) for x in rows]

def shopping_items():
    with db() as c:
        return [dict(x) for x in c.execute("SELECT * FROM shopping ORDER BY id").fetchall()]

def save(cid,role,content):
    with db() as c:
        c.execute("INSERT INTO messages(role,content,conversation_id) VALUES(?,?,?)",(role,content,cid))
        if role=="user":
            old=c.execute("SELECT title FROM conversations WHERE id=?",(cid,)).fetchone()
            if old and old["title"]=="New Chat":
                c.execute("UPDATE conversations SET title=? WHERE id=?",(content[:35],cid))

def qwen_reply(cid):
    msgs=[{"role":"system","content":"You are a friendly, helpful personal assistant. Answer clearly and simply. You run locally on the user's phone. Never claim an action was completed unless it was."}]
    for m in history(cid)[-12:]:
        msgs.append({"role":m["role"],"content":m["content"]})
    payload={"messages":msgs,"temperature":0.7,"max_tokens":220}
    req=Request(QWEN+"/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=180) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"].strip()

def cactus_post(path,payload):
    req=Request(CACTUS+path,data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"},method="POST")
    with urlopen(req,timeout=180) as r:
        return json.loads(r.read())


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

def is_shopping_request(m):
    return any(x in m.lower() for x in ["shopping list","add to my list","add to list","grocery list","groceries","buy list"])

def cactus_shopping(message):
    result=cactus_post("/complete",{"input":message})
    summaries=[]
    for step in range(5):
        if result.get("type")=="error":
            raise Exception(result.get("error","Cactus error"))
        calls=result.get("function_calls",[])
        if not calls: break
        results=[]
        for call in calls:
            if call.get("name")!="add_shopping_item":
                results.append({"success":False,"error":"Unknown tool"})
                continue
            a=call.get("arguments",{})
            item=str(a.get("item","")).strip()
            qty=float(a.get("quantity",1))
            unit=str(a.get("unit","pieces")).strip()
            if not item or qty<=0 or unit not in ["kg","grams","litres","ml","pieces"]:
                results.append({"success":False,"error":"Invalid item"})
                continue
            low=item.lower()
            msg=message.lower()
            if any(x in low for x in ["banana","apple","orange","egg","bread"]):
                unit="kg" if "kg" in msg else "grams" if "gram" in msg else "pieces"
            elif "milk" in low:
                if "ml" in msg: unit="ml"
                elif "litre" in msg or "liter" in msg: unit="litres"
            with db() as c:
                c.execute("""INSERT INTO shopping(item,quantity,unit) VALUES(?,?,?)
                ON CONFLICT(item) DO UPDATE SET quantity=excluded.quantity,unit=excluded.unit""",(item,qty,unit))
            summaries.append(f"Added {qty:g} {unit} {item} to your shopping list.")
            results.append({"success":True,"added":{"item":item,"quantity":qty,"unit":unit}})
        result=cactus_post("/complete",{"input":json.dumps(results)})
    else:
        raise Exception("Maximum tool steps reached")
    return "\n".join(summaries) if summaries else "I couldn't identify a shopping item. Please try again."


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

PAGE=r"""<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#101827"><title>My Local AI</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#101827;color:#eef3fb;font-family:Arial,sans-serif}
header{padding:17px;background:#19263a;display:flex;justify-content:space-between;align-items:center;font-size:19px;font-weight:bold}
#status{text-align:center;color:#8fe0a5;font-size:12px;padding:8px}
nav{display:flex;gap:8px;padding:10px;max-width:850px;margin:auto}
select{background:#26364c;color:white;border:1px solid #52647b;border-radius:9px;padding:9px;font-size:14px}button{border:0;border-radius:10px;padding:11px 14px;background:#347fc2;color:white;font-size:14px}
nav button{flex:1;background:#26364c}nav button.active{background:#347fc2}
main{max-width:850px;margin:auto;padding:10px}
#chatScreen,#shopScreen{display:none}#chatScreen.active,#shopScreen.active{display:block}
#chat{height:48vh;min-height:230px;overflow:auto;padding:8px}
.msg{padding:13px;margin:10px 0;border-radius:15px;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6}
.user{background:#245c91;margin-left:30px}.ai{background:#263448;margin-right:20px}
form{display:flex;gap:7px;background:#19263a;padding:9px;border-radius:14px}
input{min-width:0;flex:1;padding:13px;border:0;border-radius:10px;font-size:16px}
.tools{display:flex;gap:8px;margin-top:9px}.tools button{flex:1}
.panel{background:#19263a;border-radius:14px;padding:14px;margin:10px 0}
#items{line-height:2}.muted{color:#aab7c8;font-size:12px}
#chatList{max-height:25vh;overflow:auto}.chatrow{display:flex;gap:7px;margin:7px 0}
.chatrow button:first-child{flex:1;text-align:left;background:#26364c;overflow:hidden}
.chatrow button:last-child{background:#853e49}
#chatList button.selected{background:#347fc2}
#status.error{color:#ff9d9d}
</style></head><body>
<header><span>🌵 My Local AI</span><select id="mode" aria-label="AI mode">
<option value="auto">Auto</option>
<option value="online">Online</option>
<option value="offline">Offline</option>
</select></header>
<div id="status">● Local AI connected</div>
<nav><button id="chatTab" class="active">💬 Chat</button><button id="shopTab">🛒 Shopping list</button></nav>
<main>
<section id="chatScreen" class="active">
<div class="panel"><div style="display:flex;justify-content:space-between;align-items:center">
<b>Your conversations</b><button id="newChat">＋ New Chat</button></div><div id="chatList"></div></div>
<div id="chat"></div>
<form id="form"><input id="message" placeholder="Ask anything..." autocomplete="off" required><button id="send">Send</button></form>
<div class="tools"><button id="mic">🎤 Voice input</button><button id="deleteChat">Delete this chat</button></div>
</section>
<section id="shopScreen">
<div class="panel"><h3>🛒 Saved Shopping List</h3><div id="items">Loading...</div><p class="muted">Your list is saved on this phone.</p></div>
</section>
<p class="muted" style="text-align:center">Private local assistant · Qwen + Cactus</p>
</main>
<script>
let cid=null;
const $=id=>document.getElementById(id);
function bubble(t,k){
 const d=document.createElement('div');d.className='msg '+k;
 // Safe readable formatting: bold, inline code and line breaks.
 let s=t.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
 s=s.replace(/\*\*(.*?)\*\*/g,'<b>$1</b>').replace(/`(.*?)`/g,'<code>$1</code>');
 d.innerHTML=s; $('chat').appendChild(d);$('chat').scrollTop=$('chat').scrollHeight;
}
async function api(url,opts={}){let r=await fetch(url,opts);let d=await r.json();if(d.error)throw Error(d.error);return d}
async function loadChats(){
 let d=await api('/api/conversations');$('chatList').textContent='';
 d.conversations.forEach(x=>{
  let row=document.createElement('div');row.className='chatrow';
  let b=document.createElement('button');b.textContent=x.title||'New Chat';
  if(x.id===cid)b.classList.add('selected');
  b.onclick=()=>openChat(x.id);
  let del=document.createElement('button');del.textContent='×';del.title='Delete conversation';
  del.onclick=()=>deleteChat(x.id);
  row.append(b,del);$('chatList').append(row);
 });
}
async function openChat(id){
 cid=id;let d=await api('/api/history?conversation_id='+id);
 $('chat').textContent='';
 if(!d.messages.length)bubble('Hello! I am your local assistant. How can I help you?','ai');
 d.messages.forEach(m=>bubble(m.content,m.role==='user'?'user':'ai'));
 await loadChats();
}
async function newChat(){
 let d=await api('/api/new-chat',{method:'POST'});await openChat(d.id);
}
async function deleteChat(id){
 if(!confirm('Delete this conversation permanently?'))return;
 let d=await api('/api/delete-chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});
 cid=d.id;await openChat(cid);
}
async function refreshList(){
 let d=await api('/api/list');$('items').textContent='';
 if(!d.items.length){$('items').textContent='Your shopping list is empty.';return}
 d.items.forEach(x=>{let p=document.createElement('div');p.textContent='• '+x.quantity+' '+x.unit+' '+x.item;$('items').append(p)});
}
$('chatTab').onclick=()=>{ $('chatScreen').classList.add('active');$('shopScreen').classList.remove('active');$('chatTab').classList.add('active');$('shopTab').classList.remove('active')};
$('shopTab').onclick=()=>{ $('shopScreen').classList.add('active');$('chatScreen').classList.remove('active');$('shopTab').classList.add('active');$('chatTab').classList.remove('active');refreshList()};
$('newChat').onclick=newChat;
$('deleteChat').onclick=()=>deleteChat(cid);
$('form').onsubmit=async e=>{
 e.preventDefault();let message=$('message').value.trim();if(!message)return;
 bubble(message,'user');$('message').value='';$('send').disabled=true;$('status').textContent='● Thinking...';
 try{let d=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({input:message,conversation_id:cid,mode:$("mode").value})});bubble(d.message,'ai');$('status').textContent='● '+(d.provider||'Ready');await refreshList();await loadChats()}
 catch(err){bubble('Error: '+err.message,'ai');$('status').textContent='● Error';$('status').classList.add('error')}
 finally{$('send').disabled=false;$('message').focus()}
};
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
if(SR){let rec=new SR();rec.lang='en-IN';rec.interimResults=false;
 $('mic').onclick=()=>{try{rec.start();$('mic').textContent='Listening...'}catch(e){}};
 rec.onresult=e=>$('message').value=e.results[0][0].transcript;
 rec.onend=()=>$('mic').textContent='🎤 Voice input';
 rec.onerror=()=>{ $('mic').textContent='🎤 Voice input';alert('Voice recognition unavailable. Check microphone permission and speech service.')};
}else $('mic').onclick=()=>alert('Speech recognition is not supported by this browser.');
(async()=>{try{let d=await api('/api/conversations');if(d.conversations.length)cid=d.conversations[0].id;else await newChat();await openChat(cid);await refreshList()}catch(e){$('status').textContent='● '+e.message}})();
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def send_json(self,data):
        body=json.dumps(data).encode()
        self.send_response(200);self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    def body(self):
        n=int(self.headers.get("Content-Length",0))
        return json.loads(self.rfile.read(n) or b"{}")
    def do_GET(self):
        if self.path=="/":
            b=PAGE.encode();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
        elif self.path=="/api/status":
            self.send_json({"openrouter_key":os.path.isfile(KEY_FILE) and os.path.getsize(KEY_FILE)>0,"qwen":"local","cactus":"local"})
        elif self.path=="/api/list":self.send_json({"items":shopping_items()})
        elif self.path=="/api/conversations":self.send_json({"conversations":conversations()})
        elif self.path.startswith("/api/history"):
            from urllib.parse import urlparse,parse_qs
            q=parse_qs(urlparse(self.path).query);cid=int(q.get("conversation_id",[0])[0])
            self.send_json({"messages":history(cid)})
        else:self.send_error(404)
    def do_POST(self):
        try:
            if self.path=="/api/new-chat":
                with db() as c:
                    cur=c.execute("INSERT INTO conversations(title) VALUES('New Chat')")
                    self.send_json({"id":cur.lastrowid})
            elif self.path=="/api/delete-chat":
                cid=int(self.body().get("id",0))
                with db() as c:
                    c.execute("DELETE FROM messages WHERE conversation_id=?",(cid,))
                    c.execute("DELETE FROM conversations WHERE id=?",(cid,))
                    row=c.execute("SELECT id FROM conversations ORDER BY id DESC LIMIT 1").fetchone()
                    if row:newid=row["id"]
                    else:newid=c.execute("INSERT INTO conversations(title) VALUES('New Chat')").lastrowid
                self.send_json({"id":newid})
            elif self.path=="/api/chat":
                data=self.body();cid=int(data.get("conversation_id") or 0)
                if not cid:
                    with db() as c:cid=c.execute("INSERT INTO conversations(title) VALUES('New Chat')").lastrowid
                result=process(cid,data.get("input",""),data.get("mode","auto"));result["conversation_id"]=cid
                self.send_json(result)
            else:self.send_error(404)
        except Exception as e:self.send_json({"error":str(e)})
    def log_message(self,fmt,*args):print(fmt%args)

initialize()
print("My Local AI v3: http://127.0.0.1:8000")
print("Qwen: 8081 | Cactus: 8080")
HTTPServer(("127.0.0.1",8000),Handler).serve_forever()
