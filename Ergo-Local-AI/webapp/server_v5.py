from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
import threading, uuid, base64
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
import json, sqlite3, os, re, html, socket
from needle_actions import detect_action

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

def add_shopping_item(item, quantity, unit):
    with db() as c:
        row = c.execute(
            "SELECT quantity,unit FROM shopping WHERE item=?",
            (item,)
        ).fetchone()
        if row:
            if row["unit"] != unit:
                raise ValueError(
                    "This item already exists with unit " + row["unit"]
                    + ". Please use the same unit."
                )
            quantity = float(row["quantity"]) + quantity
            c.execute(
                "UPDATE shopping SET quantity=? WHERE item=?",
                (quantity, item)
            )
        else:
            c.execute(
                "INSERT INTO shopping(item,quantity,unit) VALUES(?,?,?)",
                (item, quantity, unit)
            )
    return {"item": item, "quantity": quantity, "unit": unit}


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

def process(cid,message,mode="auto"):
    message=message.strip()
    if not message:
        raise Exception("Please enter a message")
    if mode not in ("auto","online","offline"):
        mode="auto"

    save(cid,"user",message)

    # Contact Needle only for explicit shopping-list requests.
    action = None
    shopping_request = (
        re.search(r"\b(shopping list|grocery list)\b", message, re.I)
        and re.search(r"\b(add|put|include|save)\b", message, re.I)
    )

    if shopping_request:
        try:
            with socket.create_connection(("127.0.0.1", 8080), timeout=0.5):
                action = detect_action(message)
        except Exception as e:
            print("Needle unavailable; use the Shopping List screen:", e)

    if action:
        saved = add_shopping_item(
            action["item"], action["quantity"], action["unit"]
        )
        answer = (
            "Added to your shopping list: "
            + saved["item"] + " — "
            + str(saved["quantity"]) + " "
            + saved["unit"] + "."
        )
        save(cid,"assistant",answer)
        return {"message":answer,"provider":"Needle · Local action"}

    if mode=="offline":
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
#chatScreen,#imageScreen,#shoppingScreen{display:none}#chatScreen.active,#imageScreen.active,#shoppingScreen.active{display:block}
.shopping-row{display:flex;align-items:center;gap:7px;background:#263448;padding:10px;border-radius:10px;margin:8px 0;flex-wrap:wrap}
.shopping-row span{flex:1;min-width:110px;overflow-wrap:anywhere}
.shopping-row button{padding:9px 11px}
#shoppingForm{display:flex;flex-wrap:wrap;margin:10px 0}
#shoppingForm input{min-width:100px}
#shoppingStatus{white-space:pre-wrap}
#imagePreview{max-width:100%;border-radius:12px;margin-top:12px}#imageStatus{white-space:pre-wrap}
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
<nav><button id="chatTab" class="active">💬 Chat</button><button id="imageTab">🎨 Create Image</button><button id="shoppingTab">🛒 Shopping List</button></nav>
<main>
<section id="chatScreen" class="active">
<div class="panel"><div style="display:flex;justify-content:space-between;align-items:center">
<b>Your conversations</b><button id="newChat">＋ New Chat</button></div><div id="chatList"></div></div>
<div id="chat"></div>
<form id="form"><input id="message" placeholder="Ask anything..." autocomplete="off" required><button id="send">Send</button></form>
<div class="tools"><button id="mic">🎤 Voice input</button><button id="deleteChat">Delete this chat</button></div>
</section>
<section id="imageScreen">
<div class="panel">
<h3>🎨 AI Image Generator</h3>
<p class="muted">Cloudflare online generation with offline fallback.</p>
<label for="imageMode">Generation mode</label>
<select id="imageMode" style="width:100%;padding:12px;border-radius:10px;font-size:16px;margin:6px 0 12px">
<option value="auto" selected>Auto — Online first, offline fallback</option>
<option value="online">Online — Cloudflare FLUX.1 Schnell</option>
<option value="offline">Offline — Stable Diffusion</option>
</select>
<textarea id="imagePrompt" rows="4" style="width:100%;padding:12px;border-radius:10px;font-size:16px" placeholder="Describe the image you want..."></textarea>
<button id="generateImage" style="width:100%;margin-top:10px">Generate Image</button>
<p id="imageStatus" class="muted">Ready. Image generation may take several minutes.</p>
<img id="imagePreview" style="display:none" alt="Generated image">
</div>
</section>
<section id="shoppingScreen">
<div class="panel">
<h3>🛒 My Shopping List</h3>
<p class="muted">Add items here or ask your local assistant to add them in Chat.</p>
<form id="shoppingForm">
<input id="shoppingItem" placeholder="Item name" maxlength="80" required>
<input id="shoppingQuantity" type="number" min="0.001" max="100000" step="any" value="1" required>
<select id="shoppingUnit">
<option value="pieces">Pieces</option>
<option value="kg">Kg</option>
<option value="grams">Grams</option>
<option value="litres">Litres</option>
<option value="ml">Millilitres</option>
</select>
<button type="submit">＋ Add</button>
</form>
<p id="shoppingStatus" class="muted">Your shopping list</p>
<div id="shoppingItems"></div>
</div>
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
function showScreen(name){
 ['chat','image','shopping'].forEach(x=>{
  $(x+'Screen').classList.toggle('active',x===name);
  $(x+'Tab').classList.toggle('active',x===name);
 });
 if(name==='shopping')loadShopping();
}
$('chatTab').onclick=()=>showScreen('chat');
$('imageTab').onclick=()=>showScreen('image');
$('shoppingTab').onclick=()=>showScreen('shopping');

async function loadShopping(){
 try{
  const d=await api('/api/shopping');
  const list=$('shoppingItems');
  list.textContent='';
  if(!d.items.length){
   list.textContent='Your shopping list is empty.';
   $('shoppingStatus').textContent='No items yet.';
   return;
  }
  $('shoppingStatus').textContent=d.items.length+' item(s) in your list.';
  d.items.forEach(item=>{
   const row=document.createElement('div');
   row.className='shopping-row';
   const name=document.createElement('span');
   name.textContent=item.item+' — '+item.quantity+' '+item.unit;
   const edit=document.createElement('button');
   edit.textContent='Edit';
   edit.onclick=async()=>{
    const quantity=prompt('Enter new quantity:',item.quantity);
    if(quantity===null)return;
    const unit=prompt('Enter unit (pieces, kg, grams, litres, ml):',item.unit);
    if(unit===null)return;
    try{
     await api('/api/shopping-update',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:item.id,quantity:Number(quantity),unit:unit.trim().toLowerCase()})});
     loadShopping();
    }catch(e){alert(e.message)}
   };
   const del=document.createElement('button');
   del.textContent='Delete';
   del.onclick=async()=>{
    if(!confirm('Remove '+item.item+' from your shopping list?'))return;
    try{
     await api('/api/shopping-delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:item.id})});
     loadShopping();
    }catch(e){alert(e.message)}
   };
   row.append(name,edit,del);
   list.append(row);
  });
 }catch(e){
  $('shoppingStatus').textContent='Could not load shopping list: '+e.message;
 }
}
$('shoppingForm').onsubmit=async e=>{
 e.preventDefault();
 const item=$('shoppingItem').value.trim();
 const quantity=Number($('shoppingQuantity').value);
 const unit=$('shoppingUnit').value;
 if(!item||!Number.isFinite(quantity)||quantity<=0){
  $('shoppingStatus').textContent='Enter a valid item and quantity.';
  return;
 }
 try{
  await api('/api/shopping-add',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({item,quantity,unit})});
  $('shoppingItem').value='';
  $('shoppingQuantity').value='1';
  $('shoppingStatus').textContent='Item added successfully.';
  await loadShopping();
 }catch(e){
  $('shoppingStatus').textContent='Could not add item: '+e.message;
 }
};
async function checkImageJob(id){
 const d=await api('/api/image-job?id='+encodeURIComponent(id));
 if(d.status==='complete'){
  $('imageStatus').textContent='Image generated successfully.';
  $('imagePreview').src=d.url+'?t='+Date.now();
  $('imagePreview').style.display='block';
  $('generateImage').disabled=false;
 }else if(d.status==='error'){
  $('imageStatus').textContent='Generation failed: '+d.error;
  $('generateImage').disabled=false;
 }else{
  $('imageStatus').textContent='Generating image... Please wait. Status: '+d.status;
  setTimeout(()=>checkImageJob(id).catch(e=>{$('imageStatus').textContent=e.message;$('generateImage').disabled=false}),5000);
 }
}
$('generateImage').onclick=async()=>{
 const prompt=$('imagePrompt').value.trim();
 if(!prompt){alert('Please describe the image first.');return}
 $('generateImage').disabled=true;
 $('imagePreview').style.display='none';
 const mode=$('imageMode').value;
 $('imageStatus').textContent='Starting '+mode+' image generation...';
 try{
  const d=await api('/api/generate-image',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt,mode})});
  checkImageJob(d.job_id).catch(e=>{$('imageStatus').textContent=e.message;$('generateImage').disabled=false});
 }catch(e){$('imageStatus').textContent='Error: '+e.message;$('generateImage').disabled=false}
};
$('newChat').onclick=newChat;
$('deleteChat').onclick=()=>deleteChat(cid);
$('form').onsubmit=async e=>{
 e.preventDefault();let message=$('message').value.trim();if(!message)return;
 bubble(message,'user');$('message').value='';$('send').disabled=true;$('status').textContent='● Thinking...';
 try{let d=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({input:message,conversation_id:cid,mode:$("mode").value})});bubble(d.message,'ai');$('status').textContent='● '+(d.provider||'Ready');await loadChats()}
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
(async()=>{try{let d=await api('/api/conversations');if(d.conversations.length)cid=d.conversations[0].id;else await newChat();await openChat(cid)}catch(e){$('status').textContent='● '+e.message}})();
</script></body></html>"""


IMAGE_DIR=os.path.expanduser("~/cactus-android/webapp/generated_images")
IMAGE_API="http://127.0.0.1:8090"
IMAGE_JOBS={}
IMAGE_LOCK=threading.Lock()
IMAGE_POOL=ThreadPoolExecutor(max_workers=1)


CLOUDFLARE_ACCOUNT_FILE=os.path.expanduser("~/.config/local-ai-assistant/cloudflare_account_id")
CLOUDFLARE_TOKEN_FILE=os.path.expanduser("~/.config/local-ai-assistant/cloudflare_token")
CLOUDFLARE_IMAGE_API="https://api.cloudflare.com/client/v4/accounts/{}/ai/run/@cf/black-forest-labs/flux-1-schnell"

def save_generated_image(job_id,raw,media_type,provider,cost=None):
    extensions={"image/png":"png","image/jpeg":"jpg","image/webp":"webp"}
    if media_type not in extensions:
        raise Exception("Unsupported image format: "+str(media_type))
    os.makedirs(IMAGE_DIR,exist_ok=True)
    filename=job_id+"."+extensions[media_type]
    with open(os.path.join(IMAGE_DIR,filename),"wb") as f:
        f.write(raw)
    result={"status":"complete","filename":filename,"media_type":media_type,"provider":provider}
    if cost is not None:
        result["cost_usd"]=cost
    with IMAGE_LOCK:
        IMAGE_JOBS[job_id]=result

def generate_online_image(job_id,prompt):
    for path in (CLOUDFLARE_ACCOUNT_FILE,CLOUDFLARE_TOKEN_FILE):
        if not os.path.isfile(path) or not os.path.getsize(path):
            raise Exception("Cloudflare credential file is missing: "+os.path.basename(path))
    with open(CLOUDFLARE_ACCOUNT_FILE) as f:
        account_id=f.read().strip()
    with open(CLOUDFLARE_TOKEN_FILE) as f:
        token=f.read().strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}",account_id):
        raise Exception("Cloudflare Account ID is invalid")
    if not token:
        raise Exception("Cloudflare API token is empty")
    payload={"prompt":prompt,"steps":4}
    req=Request(CLOUDFLARE_IMAGE_API.format(account_id),
                data=json.dumps(payload).encode(),
                headers={"Authorization":"Bearer "+token,
                         "Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=300) as response:
            data=json.loads(response.read())
    except Exception as e:
        detail=""
        if hasattr(e,"read"):
            try: detail=e.read().decode("utf-8","replace")[:1000]
            except Exception: pass
        raise Exception("Cloudflare image request failed: "+(detail or str(e)))
    if not data.get("success",True):
        raise Exception("Cloudflare error: "+str(data.get("errors",[]))[:800])
    image_data=(data.get("result") or {}).get("image")
    if not image_data:
        raise Exception("Cloudflare returned no image data")
    if image_data.startswith("data:") and "," in image_data:
        image_data=image_data.split(",",1)[1]
    raw=base64.b64decode(image_data,validate=True)
    save_generated_image(job_id,raw,"image/jpeg","Cloudflare FLUX.1 Schnell")

def generate_offline_image(job_id,prompt):
    payload={"prompt":prompt,"negative_prompt":"blurry, low quality, distorted architecture, malformed building, extra buildings, unwanted objects, text, watermark, cropped temple, cartoon, oversaturated","width":384,"height":384,"steps":15,"cfg_scale":7.0,"batch_size":1,"seed":-1}
    req=Request(IMAGE_API+"/sdapi/v1/txt2img",data=json.dumps(payload).encode(),
                headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=1800) as response:
        data=json.loads(response.read())
    images=data.get("images",[])
    if not images:
        raise Exception("Local image server returned no image")
    raw=base64.b64decode(images[0].split(",",1)[-1],validate=True)
    save_generated_image(job_id,raw,"image/png","Offline Stable Diffusion")

def generate_image_job(job_id,prompt,mode):
    try:
        if mode in ("auto","online"):
            try:
                with IMAGE_LOCK:
                    IMAGE_JOBS[job_id]={"status":"generating","provider":"Cloudflare FLUX.1 Schnell"}
                generate_online_image(job_id,prompt)
                return
            except Exception as e:
                if mode=="online":
                    raise
                reason=str(e)[:250]
                with IMAGE_LOCK:
                    IMAGE_JOBS[job_id]={"status":"generating","provider":"Offline fallback","fallback_reason":reason}
                generate_offline_image(job_id,prompt)
                with IMAGE_LOCK:
                    IMAGE_JOBS[job_id]["fallback_reason"]=reason
                return
        if mode=="offline":
            with IMAGE_LOCK:
                IMAGE_JOBS[job_id]={"status":"generating","provider":"Offline Stable Diffusion"}
            generate_offline_image(job_id,prompt)
            return
        raise Exception("Invalid image mode")
    except Exception as e:
        with IMAGE_LOCK:
            IMAGE_JOBS[job_id]={"status":"error","error":str(e)[:1200]}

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
            def service_running(port):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        return True
                except OSError:
                    return False

            self.send_json({
                "openrouter_key": os.path.isfile(KEY_FILE) and os.path.getsize(KEY_FILE) > 0,
                "qwen": service_running(8081),
                "cactus": service_running(8080),
                "image_server": service_running(8090)
            })
        elif self.path.startswith("/api/image-job"):
            q=parse_qs(urlparse(self.path).query)
            jid=q.get("id",[""])[0]
            with IMAGE_LOCK:
                job=IMAGE_JOBS.get(jid)
                result=dict(job) if job else {"status":"unknown"}
            if result.get("status")=="complete":
                result["url"]="/generated_images/"+result["filename"]
            self.send_json(result)
        elif self.path.startswith("/generated_images/"):
            filename=os.path.basename(urlparse(self.path).path)
            mime={".png":"image/png",".jpg":"image/jpeg",".webp":"image/webp"}.get(os.path.splitext(filename)[1].lower())
            if not mime or not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|webp)",filename):
                self.send_error(404);return
            path=os.path.join(IMAGE_DIR,filename)
            if not os.path.isfile(path):
                self.send_error(404);return
            with open(path,"rb") as f: body=f.read()
            self.send_response(200);self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        elif self.path=="/api/shopping":
            self.send_json({"items":shopping_items()})
        elif self.path=="/api/conversations":self.send_json({"conversations":conversations()})
        elif self.path.startswith("/api/history"):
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
            elif self.path=="/api/shopping-add":
                data=self.body()
                item=str(data.get("item","")).strip()
                quantity=data.get("quantity")
                unit=str(data.get("unit","")).lower().strip()
                allowed={"kg","grams","litres","ml","pieces"}
                if not item or len(item)>80: raise ValueError("Enter an item name up to 80 characters")
                if isinstance(quantity,bool) or not isinstance(quantity,(int,float)) or quantity<=0 or quantity>100000: raise ValueError("Enter a valid positive quantity")
                if unit not in allowed: raise ValueError("Invalid unit")
                add_shopping_item(item,float(quantity),unit)
                self.send_json({"items":shopping_items(),"message":"Item saved"})
            elif self.path=="/api/shopping-update":
                data=self.body()
                item_id=data.get("id")
                quantity=data.get("quantity")
                unit=str(data.get("unit","")).lower().strip()
                allowed={"kg","grams","litres","ml","pieces"}
                if isinstance(item_id,bool) or not isinstance(item_id,int) or item_id<=0: raise ValueError("Invalid item ID")
                if isinstance(quantity,bool) or not isinstance(quantity,(int,float)) or quantity<=0 or quantity>100000: raise ValueError("Enter a valid positive quantity")
                if unit not in allowed: raise ValueError("Invalid unit")
                with db() as c:
                    cur=c.execute("UPDATE shopping SET quantity=?,unit=? WHERE id=?",(float(quantity),unit,item_id))
                    if cur.rowcount==0: raise ValueError("Shopping item not found")
                self.send_json({"items":shopping_items(),"message":"Item updated"})
            elif self.path=="/api/shopping-delete":
                data=self.body()
                item_id=data.get("id")
                if isinstance(item_id,bool) or not isinstance(item_id,int) or item_id<=0: raise ValueError("Invalid item ID")
                with db() as c:
                    cur=c.execute("DELETE FROM shopping WHERE id=?",(item_id,))
                    if cur.rowcount==0: raise ValueError("Shopping item not found")
                self.send_json({"items":shopping_items(),"message":"Item deleted"})
            elif self.path=="/api/generate-image":
                data=self.body()
                prompt=str(data.get("prompt","")).strip()
                mode=str(data.get("mode","auto")).lower()
                if not prompt: raise Exception("Please enter an image description")
                if len(prompt)>2000: raise Exception("Image description is too long")
                if mode not in ("auto","online","offline"): raise Exception("Invalid image mode")
                jid=uuid.uuid4().hex
                with IMAGE_LOCK:
                    IMAGE_JOBS[jid]={"status":"queued","mode":mode}
                IMAGE_POOL.submit(generate_image_job,jid,prompt,mode)
                self.send_json({"job_id":jid,"status":"queued","mode":mode})
            elif self.path=="/api/chat":
                data=self.body();cid=int(data.get("conversation_id") or 0)
                if not cid:
                    with db() as c:cid=c.execute("INSERT INTO conversations(title) VALUES('New Chat')").lastrowid
                result=process(cid,data.get("input",""),data.get("mode","auto"));result["conversation_id"]=cid
                self.send_json(result)
            else:self.send_error(404)
        except Exception as e:self.send_json({"error":str(e)})
    def log_message(self,fmt,*args):print(fmt%args)

if __name__ == "__main__":
    initialize()
    print("My Local AI v3: http://127.0.0.1:8000")
    print("Qwen: 8081 | Cactus: 8080")
    ThreadingHTTPServer(("127.0.0.1",8000),Handler).serve_forever()
