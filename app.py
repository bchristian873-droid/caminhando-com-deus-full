import os, json, hmac, hashlib, csv, datetime, secrets
from flask import Flask, render_template, request, redirect, url_for, send_file, flash, session, jsonify
import qrcode
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
REG_CSV = os.path.join(BASE_DIR, "registos.csv")
TICKETS_DIR = os.path.join(BASE_DIR, "static", "tickets")
SECRET_FILE = os.path.join(BASE_DIR, "secret.key")

# load secret
with open(SECRET_FILE, "r", encoding="utf-8") as f:
    HMAC_SECRET = f.read().strip().encode("utf-8")

ADMIN_USER = "admin"
ADMIN_PW = "Deusama1"  # já definido por ti

app = Flask(__name__)
app.secret_key = secrets.token_urlsafe(24)

EVENT_NAME = "Conferência Caminhando Com Deus"

def sign_ticket(ticket_id: str) -> str:
    return hmac.new(HMAC_SECRET, ticket_id.encode('utf-8'), hashlib.sha256).hexdigest()

def generate_ticket_id(name, email):
    stamp = datetime.datetime.utcnow().isoformat()
    raw = f"{name}|{email}|{stamp}|{secrets.token_hex(8)}"
    return hashlib.sha1(raw.encode()).hexdigest()

def save_registration(ticket_id, name, email, signature):
    created = datetime.datetime.utcnow().isoformat()
    row = [ticket_id, name, email, created, signature, "available"]
    write_header = False
    if not os.path.exists(REG_CSV):
        write_header = True
    with open(REG_CSV, "a", newline='', encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["ticket_id","name","email","created_at","signature","status"])
        writer.writerow(row)

def qr_payload(ticket_id):
    sig = sign_ticket(ticket_id)
    return json.dumps({"event": EVENT_NAME, "ticket_id": ticket_id, "sig": sig}, separators=(',',':'))

def create_ticket_image(ticket_id, name):
    payload = qr_payload(ticket_id)
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    # create card
    card_w, card_h = 800, 1200
    card = Image.new("RGB", (card_w, card_h), (255,255,255))
    # paste event image
    try:
        hero = Image.open(os.path.join("static","event.png")).convert("RGB")
        hero = hero.resize((card_w, int(card_h*0.45)))
        card.paste(hero, (0,0))
    except Exception:
        pass
    # paste QR bottom-left
    qr_size = 300
    qr_img = qr_img.resize((qr_size, qr_size))
    card.paste(qr_img, (40, card_h - qr_size - 80))

    # draw text
    draw = ImageDraw.Draw(card)
    try:
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        ftitle = ImageFont.truetype(font_path, 32)
        fsmall = ImageFont.truetype(font_path, 22)
    except Exception:
        ftitle = ImageFont.load_default()
        fsmall = ImageFont.load_default()

    draw.text((360, card_h - 220), f"Nome: {name}", font=fsmall, fill=(0,0,0))
    draw.text((360, card_h - 180), f"ID: {ticket_id[:12]}", font=fsmall, fill=(0,0,0))

    out_path = os.path.join(TICKETS_DIR, f"{ticket_id}.png")
    card.save(out_path)
    return out_path, payload

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip()
        if not name or not email:
            flash("Nome e email são obrigatórios.", "danger")
            return redirect(url_for("register"))
        ticket_id = generate_ticket_id(name, email)
        sig = sign_ticket(ticket_id)
        save_registration(ticket_id, name, email, sig)
        img_path, payload = create_ticket_image(ticket_id, name)
        return render_template("ticket.html", ticket_id=ticket_id, img_url=url_for("static", filename=f"tickets/{ticket_id}.png"), payload=payload)
    return render_template("register.html")

@app.route("/download/<ticket_id>")
def download_ticket(ticket_id):
    path = os.path.join(TICKETS_DIR, f"{ticket_id}.png")
    if not os.path.exists(path):
        return "Ticket not found", 404
    return send_file(path, as_attachment=True, download_name=f"ticket_{ticket_id}.png")

@app.route("/verificar", methods=["GET","POST"])
def verificar():
    result = None
    if request.method == "POST":
        ticket_id = request.form.get("ticket_id","").strip()
        sig = request.form.get("sig","").strip()
        expected = sign_ticket(ticket_id)
        if not ticket_id or not sig:
            result = ("error","Payload inválido")
        elif not hmac.compare_digest(expected, sig):
            result = ("error","Assinatura inválida")
        else:
            # check CSV
            found = False
            status = None
            rows = []
            if os.path.exists(REG_CSV):
                with open(REG_CSV, newline='', encoding="utf-8") as f:
                    r = csv.DictReader(f)
                    for row in r:
                        rows.append(row)
                        if row["ticket_id"] == ticket_id:
                            found = True
                            status = row.get("status","available")
            if not found:
                result = ("error","Bilhete não existe")
            elif status == "used":
                result = ("error","Bilhete já utilizado")
            else:
                # mark used
                # rewrite CSV with updated status
                for row in rows:
                    if row["ticket_id"] == ticket_id:
                        row["status"] = "used"
                # write back
                with open(REG_CSV, "w", newline='', encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=["ticket_id","name","email","created_at","signature","status"])
                    w.writeheader()
                    for r in rows:
                        w.writerow(r)
                result = ("ok", f"VÁLIDO — marcado USED ({ticket_id[:8]})")
    return render_template("verificar.html", result=result)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        user = request.form.get("username","").strip()
        pw = request.form.get("password","").strip()
        if user == ADMIN_USER and pw == ADMIN_PW:
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Credenciais inválidas", "danger")
    return render_template("login.html")

@app.route("/admin")
def admin():
    if not session.get("admin"):
        return redirect(url_for("login"))
    rows = []
    if os.path.exists(REG_CSV):
        with open(REG_CSV, newline='', encoding="utf-8") as f:
            r = csv.DictReader(f)
            for row in r:
                rows.append(row)
    return render_template("admin.html", rows=rows)

@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("index"))
