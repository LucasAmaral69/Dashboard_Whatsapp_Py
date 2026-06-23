from flask import Flask, render_template_string, request, redirect, url_for, session
import sqlite3
from datetime import datetime
import math
import random
from pathlib import Path
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "chave_super_secreta_para_o_saas"
DB_PATH = Path(__file__).with_name("app.db")
STATUS_OPCOES = ["Lead", "Cliente", "Dúvida", "Pós-venda", "Encerrado"]

def conectar_banco():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn

def tratar_erro_banco(erro, contexto="operação"):
    print(f"[BANCO] Falha na {contexto}: {erro}")

def valor_monetario(valor):
    if not valor:
        return 0.0
    valor = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in valor:
        valor = valor.replace(".", "").replace(",", ".")
    try:
        return float(valor)
    except ValueError:
        return 0.0

def normalizar_data_br(data):
    data = (data or "").strip()
    if not data:
        return ""
    try:
        return datetime.strptime(data, "%d/%m/%Y").strftime("%d/%m/%Y")
    except ValueError:
        return data[:10]

def coluna_existe(cursor, tabela, coluna):
    cursor.execute(f"PRAGMA table_info({tabela})")
    return coluna in [row[1] for row in cursor.fetchall()]

# =========================
# BANCO DE DADOS
# =========================
def criar_banco():
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS mensagens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            nome TEXT NOT NULL,
            numero TEXT NOT NULL,
            mensagem TEXT NOT NULL,
            status TEXT NOT NULL,
            data_hora TEXT NOT NULL,
            email TEXT DEFAULT '',
            endereco TEXT DEFAULT '',
            valor_fatura REAL DEFAULT 0.0,
            data_vencimento TEXT DEFAULT '',
            observacoes TEXT DEFAULT ''
        )
        """)
        for coluna, tipo in {
            "email": "TEXT DEFAULT ''",
            "endereco": "TEXT DEFAULT ''",
            "valor_fatura": "REAL DEFAULT 0.0",
            "data_vencimento": "TEXT DEFAULT ''",
            "observacoes": "TEXT DEFAULT ''",
        }.items():
            if not coluna_existe(cursor, "mensagens", coluna):
                cursor.execute(f"ALTER TABLE mensagens ADD COLUMN {coluna} {tipo}")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            senha TEXT NOT NULL
        )
        """)
        cursor.execute("SELECT COUNT(*) FROM usuarios")
        if cursor.fetchone()[0] == 0:
            senha_1 = generate_password_hash("123456")
            cursor.execute("INSERT INTO usuarios (nome, email, senha) VALUES (?, ?, ?)",
                           ("Empresa Alfa", "alfa@teste.com", senha_1))
            senha_2 = generate_password_hash("654321")
            cursor.execute("INSERT INTO usuarios (nome, email, senha) VALUES (?, ?, ?)",
                           ("Empresa Beta", "beta@teste.com", senha_2))
            print("\nCONTAS DE TESTE RECONECTADAS:")
            print("Alfa: alfa@teste.com | 123456")
            print("Beta: beta@teste.com | 654321\n")
        conn.commit()
        conn.close()
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "cria??o/migra??o do banco")


def inserir_mensagem(usuario_id, nome, numero, mensagem, status, email="", endereco="", valor_fatura=0.0, data_vencimento="", observacoes=""):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        data_hora = datetime.now().strftime("%d/%m/%Y %H:%M")
        cursor.execute("""
        INSERT INTO mensagens(usuario_id, nome, numero, mensagem, status, data_hora, email, endereco, valor_fatura, data_vencimento, observacoes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (usuario_id, nome, numero, mensagem, status, data_hora, email, endereco, valor_fatura, data_vencimento, observacoes))
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "inser??o de mensagem")
        return False

def buscar_mensagens_paginado(usuario_id, pesquisa="", status="Todos", limite=10, pagina=1):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        sql_base = """
            FROM mensagens m
            WHERE m.id IN (
                SELECT MAX(id) FROM mensagens WHERE usuario_id = ? GROUP BY numero
            )
            AND (m.nome LIKE ? OR m.numero LIKE ? OR m.mensagem LIKE ? OR m.email LIKE ? OR m.endereco LIKE ? OR m.observacoes LIKE ?)
        """
        termo = f"%{pesquisa}%"
        valores = (usuario_id, termo, termo, termo, termo, termo, termo)
        if status != "Todos":
            sql_base += " AND m.status = ?"
            valores += (status,)
        cursor.execute("SELECT COUNT(*)" + sql_base, valores)
        total_filtrado = cursor.fetchone()[0]
        sql_dados = """
            SELECT m.id, m.usuario_id, m.nome, m.numero, m.mensagem, m.status, m.data_hora,
                   m.email, m.endereco, m.valor_fatura, m.data_vencimento, m.observacoes
        """ + sql_base + " ORDER BY m.nome COLLATE NOCASE ASC LIMIT ? OFFSET ?"
        offset = (pagina - 1) * limite
        cursor.execute(sql_dados, valores + (limite, offset))
        dados = cursor.fetchall()
        conn.close()
        return dados, total_filtrado
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "busca paginada")
        return [], 0


def buscar_mensagem_por_id(usuario_id, id_mensagem):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mensagens WHERE id = ? AND usuario_id = ?", (id_mensagem, usuario_id))
        dado = cursor.fetchone()
        conn.close()
        return dado
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "busca por id")
        return None


def buscar_historico_cliente(usuario_id, numero):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM mensagens WHERE numero = ? AND usuario_id = ? ORDER BY id ASC", (numero, usuario_id))
        dados = cursor.fetchall()
        conn.close()
        return dados
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "hist?rico do cliente")
        return []


def buscar_contatos_crm(usuario_id, pesquisa="", status="Todos"):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        sql = """
            SELECT m.id, m.usuario_id, m.nome, m.numero, m.mensagem, m.status, m.data_hora,
                   m.email, m.endereco, m.valor_fatura, m.data_vencimento, m.observacoes
            FROM mensagens m
            WHERE m.id IN (SELECT MAX(id) FROM mensagens WHERE usuario_id = ? GROUP BY numero)
              AND (m.nome LIKE ? OR m.numero LIKE ? OR m.email LIKE ? OR m.endereco LIKE ? OR m.observacoes LIKE ?)
        """
        termo = f"%{pesquisa}%"
        valores = (usuario_id, termo, termo, termo, termo, termo)
        if status != "Todos":
            sql += " AND m.status = ?"
            valores += (status,)
        sql += " ORDER BY m.nome COLLATE NOCASE ASC"
        cursor.execute(sql, valores)
        dados = cursor.fetchall()
        conn.close()
        return dados
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "busca de contatos CRM")
        return []


def buscar_contato_por_numero(usuario_id, numero):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM mensagens
            WHERE usuario_id = ? AND numero = ?
            ORDER BY id DESC LIMIT 1
        """, (usuario_id, numero))
        dado = cursor.fetchone()
        conn.close()
        return dado
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "busca do contato")
        return None


def atualizar_contato_por_numero(usuario_id, numero, dados):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE mensagens
            SET nome=?, email=?, endereco=?, valor_fatura=?, data_vencimento=?, observacoes=?, status=?
            WHERE numero=? AND usuario_id=?
        """, (
            dados["nome"], dados["email"], dados["endereco"], dados["valor_fatura"],
            dados["data_vencimento"], dados["observacoes"], dados["status"], numero, usuario_id
        ))
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "atualiza??o do contato")
        return False


def atualizar_status_por_numero(usuario_id, numero, novo_status):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("UPDATE mensagens SET status = ? WHERE numero = ? AND usuario_id = ?", (novo_status, numero, usuario_id))
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "atualiza??o de status")
        return False


def contar_status(usuario_id, status):
    try:
        conn = conectar_banco()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*) FROM mensagens
            WHERE id IN (SELECT MAX(id) FROM mensagens WHERE usuario_id = ? GROUP BY numero)
            AND status = ?
        """, (usuario_id, status))
        quantidade = cursor.fetchone()[0]
        conn.close()
        return quantidade
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "contagem de status")
        return 0


def enviar_whatsapp(numero, mensagem):
    # Ponto de integra??o: conecte aqui sua automa??o real do WhatsApp/Zap.
    print(f"[WHATSAPP:PENDENTE] {numero}: {mensagem}")
    return True


def preparar_dados_contato(form):
    status = form.get("status", "Lead")
    if status not in STATUS_OPCOES:
        status = "Lead"
    return {
        "nome": (form.get("nome") or "Cliente").strip(),
        "email": (form.get("email") or "").strip(),
        "endereco": (form.get("endereco") or "").strip(),
        "valor_fatura": valor_monetario(form.get("valor_fatura")),
        "data_vencimento": normalizar_data_br(form.get("data_vencimento")),
        "observacoes": (form.get("observacoes") or "").strip(),
        "status": status,
    }

criar_banco()

# =========================
# UI GLOW PREMIUM ENGINE (CSS COMPARTILHADO)
# =========================
CSS_COMPARTILHADO = """
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
    :root {
        --bg-total: #000000;
        --bg-card: #08080c;
        --bg-input: #101016;
        --border-color: #1a1a26;
        --border-hover: #2d2d3f;
        --text-primary: #ffffff;
        --text-secondary: #7f8ea3;
        --accent: #10b981;
        --accent-glow: rgba(16, 185, 129, 0.15);
        --danger: #ff4a4a;
    }
    
    * { box-sizing: border-box; font-family: 'Plus Jakarta Sans', sans-serif; }
    
    body { 
        background-color: var(--bg-total); 
        margin: 0; 
        color: var(--text-primary); 
        -webkit-font-smoothing: antialiased;
        overflow-x: hidden;
    }
    
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: var(--bg-total); }
    ::-webkit-scrollbar-thumb { background: #222; border-radius: 10px; }
    ::-webkit-scrollbar-thumb:hover { background: #333; }
    
    input, select, textarea {
        background: var(--bg-input); 
        color: var(--text-primary);
        border: 1px solid var(--border-color); 
        padding: 14px 18px;
        border-radius: 12px; 
        font-size: 14px; 
        outline: none; 
        transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
    }
    input:focus, select:focus, textarea:focus { 
        border-color: var(--accent); 
        box-shadow: 0 0 20px var(--accent-glow);
        background: #0d0d14;
    }
    
    button, .btn-prime {
        background: var(--accent); 
        color: #000; 
        border: none; 
        padding: 14px 24px;
        border-radius: 12px; 
        font-weight: 700; 
        cursor: pointer; 
        font-size: 14px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
        text-decoration: none;
    }
    button:hover, .btn-prime:hover { 
        background: #14d495; 
        transform: translateY(-2px); 
        box-shadow: 0 8px 24px rgba(16, 185, 129, 0.3); 
    }
    
    .premium-panel {
        background: var(--bg-card);
        border: 1px solid var(--border-color);
        border-radius: 20px;
        padding: 30px;
        transition: border-color 0.3s, box-shadow 0.3s;
    }
    .premium-panel:hover {
        border-color: var(--border-hover);
        box-shadow: 0 10px 40px rgba(0,0,0,0.5);
    }

    .app-layout { display: flex; min-height: 100vh; background: #000; }
    
    .sidebar { width: 280px; background: #050508; border-right: 1px solid var(--border-color); padding: 35px 24px; display: flex; flex-direction: column; justify-content: space-between; position: fixed; height: 100vh; left: 0; top: 0; }
    .sidebar .brand { font-size: 22px; font-weight: 800; color: #fff; text-decoration: none; letter-spacing: -1px; }
    .sidebar .brand span { color: var(--accent); }
    .nav-links { display: flex; flex-direction: column; gap: 10px; margin-top: 40px; flex: 1; }
    .nav-item { display: flex; align-items: center; gap: 12px; padding: 14px 16px; border-radius: 12px; color: var(--text-secondary); text-decoration: none; font-weight: 600; font-size: 14px; transition: all 0.2s; }
    .nav-item:hover { color: #fff; background: rgba(255,255,255,0.02); }
    .nav-item.active { color: #fff; background: rgba(255,255,255,0.03); border-left: 3px solid var(--accent); border-radius: 4px 12px 12px 4px; padding-left: 13px; }
    
    .device-box { background: #0b0b11; border: 1px solid var(--border-color); padding: 16px; border-radius: 14px; margin-bottom: 10px; }
    .device-status { display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; }
    .device-status.online { color: #34d399; }
    .device-status.offline { color: #ff4a4a; }
    .btn-qr { display: block; width: 100%; text-align: center; margin-top: 10px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-color); color: #fff; padding: 8px; border-radius: 8px; font-size: 12px; text-decoration: none; font-weight: 600; transition: all 0.2s; }
    .btn-qr:hover { border-color: var(--accent); background: rgba(16, 185, 129, 0.05); }

    .main-content { flex: 1; margin-left: 280px; padding: 45px 5%; overflow-y: auto; }
</style>
"""

# =========================
# COMPONENTE REUTILIZÁVEL: SIDEBAR
# =========================
SIDEBAR_JINJA = """
<div class="sidebar">
    <div>
        <a href="/" class="brand">zap<span>crm</span></a>
        <div class="nav-links">
            <a href="/dashboard" class="nav-item {% if aba_ativa == 'dashboard' %}active{% endif %}">📊 Painel Geral</a>
            <a href="/crm" class="nav-item {% if aba_ativa == 'crm' %}active{% endif %}">CRM de Contatos</a>
            <a href="/mensagens-unicas" class="nav-item {% if aba_ativa == 'unicas' %}active{% endif %}">💬 Mensagem Única</a>
            <a href="/configuracoes" class="nav-item {% if aba_ativa == 'config' %}active{% endif %}">⚙️ Configurações</a>
        </div>
    </div>
    <div>
        <div class="device-box">
            {% if whatsapp_conectado %}
                <div class="device-status online"><span style="animation: pulse 2s infinite;">●</span> WhatsApp Ativo</div>
                <div style="font-size:11px; color:var(--text-secondary); margin-top:4px;">Sessão: +55 (31) 99824-3812</div>
                <a href="/desconectar-qr" class="btn-qr" style="color:var(--danger);">Desconectar Instância</a>
            {% else %}
                <div class="device-status offline">● Dispositivo Desconectado</div>
                <a href="/qrcode" class="btn-qr">Emparelhar WhatsApp</a>
            {% endif %}
        </div>
        <div style="color: var(--text-secondary); font-size: 11px; font-weight: 500; text-align: center; border-top: 1px solid var(--border-color); padding-top: 15px;">
            V2.5 Premium Active
        </div>
    </div>
</div>
"""

# =========================
# TEMPLATES HTML
# =========================
HTML_LANDING_PAGE = """
<!DOCTYPE html>
<html>
<head>
    <title>ZapCRM — Gestão Avançada de WhatsApp</title>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-total: #000000;
            --bg-card: #08080c;
            --bg-input: #101016;
            --border-color: #1a1a26;
            --border-hover: #2d2d3f;
            --text-primary: #ffffff;
            --text-secondary: #7f8ea3;
            --accent: #10b981;
            --accent-glow: rgba(16, 185, 129, 0.15);
            --danger: #ff4a4a;
        }
        * { box-sizing: border-box; font-family: 'Plus Jakarta Sans', sans-serif; }
        body { 
            background-color: var(--bg-total); 
            margin: 0; 
            color: var(--text-primary); 
            -webkit-font-smoothing: antialiased;
            overflow-x: hidden;
        }
        .navbar { display: flex; justify-content: space-between; align-items: center; padding: 30px 8%; background: rgba(0,0,0,0.7); border-bottom: 1px solid var(--border-color); backdrop-filter: blur(20px); position: sticky; top: 0; z-index: 100; }
        .logo { font-size: 22px; font-weight: 800; letter-spacing: -1px; }
        .logo span { color: var(--accent); text-shadow: 0 0 15px var(--accent-glow); }
        .btn-login { color: var(--text-primary); text-decoration: none; font-weight: 600; font-size: 14px; transition: all 0.2s; border: 1px solid var(--border-color); padding: 10px 22px; border-radius: 12px; background: rgba(255,255,255,0.02); }
        .btn-login:hover { border-color: var(--accent); box-shadow: 0 0 15px var(--accent-glow); }
        
        .hero { max-width: 900px; margin: 120px auto 80px auto; text-align: center; padding: 0 20px; }
        .hero h1 { font-size: 64px; font-weight: 800; line-height: 1.1; letter-spacing: -2.5px; margin-bottom: 28px; background: linear-gradient(to bottom, #fff 50%, #64748b); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
        .hero p { font-size: 19px; color: var(--text-secondary); line-height: 1.7; max-width: 650px; margin: 0 auto 45px auto; }
        .btn-cta { display: inline-block; background: #ffffff; color: #000000; padding: 18px 38px; text-decoration: none; border-radius: 14px; font-weight: 700; font-size: 16px; transition: all 0.2s; }
        .btn-cta:hover { background: var(--accent); color: #000; transform: scale(1.03); box-shadow: 0 10px 30px var(--accent-glow); }
    </style>
</head>
<body>
    <div class="navbar">
        <div class="logo">zap<span>crm</span></div>
        <a href="/login" class="btn-login">Acessar Console →</a>
    </div>
    <div class="hero">
        <h1>Gerencie sua operação de WhatsApp em nível industrial.</h1>
        <p>A central cirúrgica para monitorar leads, pipelines e mensagens em tempo real. Projetado milimetricamente para performance e velocidade.</p>
        <a href="/login" class="btn-cta">Iniciar Demonstração Premium</a>
    </div>
</body>
</html>
"""

HTML_LOGIN = """
<!DOCTYPE html>
<html>
<head>
    <title>Login — ZapCRM</title>
    {{ css_compartilhado | safe }}
    <style>
        body { display: flex; justify-content: center; align-items: center; height: 100vh; background: #000; }
        .login-box { background: linear-gradient(180deg, #08080d 0%, #020204 100%); padding: 50px 40px; border-radius: 24px; border: 1px solid var(--border-color); width: 100%; max-width: 420px; box-shadow: 0 25px 50px rgba(0,0,0,0.8); }
        .login-box h2 { margin: 0 0 8px 0; font-size: 28px; font-weight: 800; text-align: center; letter-spacing: -1px; }
        .login-box p { text-align: center; color: var(--text-secondary); font-size: 14px; margin: 0 0 35px 0; }
        .error { background: rgba(255, 74, 74, 0.08); color: var(--danger); padding: 14px; border-radius: 12px; font-size: 13px; margin-bottom: 24px; border: 1px solid rgba(255, 74, 74, 0.2); text-align: center; }
    </style>
</head>
<body>
    <div class="login-box">
        <h2>Autenticação</h2>
        <p>Acesse os servidores centrais do ZapCRM</p>
        {% if erro %} <div class="error">⚠️ {{erro}}</div> {% endif %}
        <form method="POST" action="/login">
            <input type="email" name="email" placeholder="E-mail corporativo" required style="width:100%; margin-bottom:18px;">
            <input type="password" name="senha" placeholder="Senha mestre de segurança" required style="width:100%; margin-bottom:28px;">
            <button type="submit" style="width: 100%;">Conectar à Infraestrutura</button>
        </form>
    </div>
</body>
</html>
"""

HTML_DASHBOARD_PROTEGIDA = """
<!DOCTYPE html>
<html>
<head>
    <title>Dashboard — ZapCRM</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    {{ css_compartilhado | safe }}
    <style>
        .top-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 45px; }
        .top-bar h2 { margin: 0; font-weight: 800; font-size: 26px; letter-spacing: -1px; }
        .btn-logout { border: 1px solid var(--border-color); color: var(--text-secondary); text-decoration: none; padding: 12px 20px; border-radius: 12px; font-size: 13px; font-weight: 600; transition: all 0.2s; }
        .btn-logout:hover { background: rgba(255, 74, 74, 0.1); color: var(--danger); border-color: rgba(255, 74, 74, 0.2); }
        
        .cards-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 24px; margin-bottom: 45px; }
        .card-stat { background: linear-gradient(180deg, #08080d 0%, #040407 100%); padding: 26px; border-radius: 16px; border: 1px solid var(--border-color); }
        .card-stat h4 { margin: 0 0 10px 0; font-size: 11px; font-weight: 700; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 1px; }
        .card-stat div { font-size: 36px; font-weight: 800; letter-spacing: -1px; }
        
        .workspace { display: grid; grid-template-columns: 2.7fr 1.3fr; gap: 35px; }
        @media (max-width: 1200px) { .workspace { grid-template-columns: 1fr; } }
        
        .filters { display: flex; gap: 14px; margin-bottom: 28px; flex-wrap: wrap; }
        .filters input { flex: 1; min-width: 240px; }
        
        table { width: 100%; border-collapse: separate; border-spacing: 0 8px; margin-top: -8px; }
        th { color: var(--text-secondary); font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 1px; padding: 16px 20px; text-align: left; }
        td { padding: 18px 20px; background: #050508; border-top: 1px solid var(--border-color); border-bottom: 1px solid var(--border-color); font-size: 14px; color: #e2e8f0; }
        td:first-child { border-left: 1px solid var(--border-color); border-top-left-radius: 12px; border-bottom-left-radius: 12px; }
        td:last-child { border-right: 1px solid var(--border-color); border-top-right-radius: 12px; border-bottom-right-radius: 12px; }
        tr:hover td { background: #0c0c12; border-color: var(--border-hover); }
        
        .status-dot { display: inline-flex; align-items: center; gap: 8px; padding: 6px 14px; border-radius: 30px; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; }
        .status-dot.Lead { background: rgba(59, 130, 246, 0.08); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.15); }
        .status-dot.Cliente { background: rgba(16, 185, 129, 0.08); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.15); }
        .status-dot.Dúvida { background: rgba(245, 158, 11, 0.08); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.15); }
        .status-dot.Pós-venda { background: rgba(139, 92, 246, 0.08); color: #a78bfa; border: 1px solid rgba(139, 92, 246, 0.15); }
        .status-dot.Encerrado { background: rgba(255, 74, 74, 0.08); color: #f87171; border: 1px solid rgba(255, 74, 74, 0.15); }
        
        .btn-action { background: rgba(255,255,255,0.02); color: var(--text-secondary); border: 1px solid var(--border-color); padding: 8px 14px; font-size: 12px; font-weight: 600; border-radius: 8px; text-decoration: none; }
        .btn-action:hover { border-color: var(--text-primary); color: #fff; background: rgba(255,255,255,0.05); }
        .btn-talk { border-color: var(--accent); color: var(--accent); background: rgba(16, 185, 129, 0.02); }
        .btn-talk:hover { background: var(--accent); color: #000; }
        .btn-delete { color: var(--danger); border-color: rgba(255,74,74,0.15); }
        .btn-delete:hover { background: var(--danger); color: #000; border-color: var(--danger); }
        
        .paginacao { display: flex; justify-content: flex-end; align-items: center; gap: 14px; margin-top: 30px; font-size: 13px; color: var(--text-secondary); }
        .btn-nav { background: var(--bg-input); border: 1px solid var(--border-color); color: var(--text-primary); text-decoration: none; padding: 8px 14px; border-radius: 8px; font-weight: 600; }
        .btn-nav.disabled { opacity: 0.2; pointer-events: none; }
        canvas { max-width: 220px !important; max-height: 220px !important; }
    </style>
</head>
<body>
    <div class="app-layout">
        {{ sidebar_html | safe }}
        
        <div class="main-content">
            <div class="top-bar">
                <h2>{{session['usuario_nome']}} <span style="color: var(--text-secondary); font-size:15px; font-weight:500; margin-left: 6px;">/ Console Operacional</span></h2>
                <a href="/logout" class="btn-logout">Desconectar Terminal 🚪</a>
            </div>

            <div class="cards-grid">
                <div class="card-stat" style="border-top: 2px solid #fff;"><h4>Contatos Ativos</h4><div>{{total_geral}}</div></div>
                <div class="card-stat" style="border-top: 2px solid #60a5fa;"><h4>Leads</h4><div>{{leads}}</div></div>
                <div class="card-stat" style="border-top: 2px solid #34d399;"><h4>Clientes</h4><div>{{clientes}}</div></div>
                <div class="card-stat" style="border-top: 2px solid #fbbf24;"><h4>Dúvidas</h4><div>{{duvidas}}</div></div>
                <div class="card-stat" style="border-top: 2px solid #f87171;"><h4>Encerrados</h4><div>{{encerrados}}</div></div>
            </div>

            <div class="workspace">
                <div class="premium-panel">
                    <h3 style="margin: 0 0 24px 0; font-size: 18px; font-weight: 700;">Pipeline de Atendimento</h3>
                    
                    <form method="GET" action="/dashboard" id="mainFilter" class="filters">
                        <input type="text" name="pesquisa" placeholder="Filtrar por nome, número, mensagem, email ou endereço..." value="{{pesquisa}}">
                        <select name="status" onchange="document.getElementById('mainFilter').submit()">
                            <option {% if filtro_status == 'Todos' %}selected{% endif %}>Todos</option>
                            <option {% if filtro_status == 'Lead' %}selected{% endif %}>Lead</option>
                            <option {% if filtro_status == 'Cliente' %}selected{% endif %}>Cliente</option>
                            <option {% if filtro_status == 'Dúvida' %}selected{% endif %}>Dúvida</option>
                            <option {% if filtro_status == 'Pós-venda' %}selected{% endif %}>Pós-venda</option>
                            <option {% if filtro_status == 'Encerrado' %}selected{% endif %}>Encerrado</option>
                        </select>
                        <select name="limite" onchange="document.getElementById('mainFilter').submit()">
                            <option value="10" {% if limite == 10 %}selected{% endif %}>10 registros</option>
                            <option value="20" {% if limite == 20 %}selected{% endif %}>20 registros</option>
                            <option value="30" {% if limite == 30 %}selected{% endif %}>30 registros</option>
                        </select>
                        <input type="hidden" name="pagina" value="{{pagina}}">
                    </form>

                    <table>
                        <thead>
                            <tr>
                                <th>Identificação</th>
                                <th>Canal</th>
                                <th>Última Ocorrência</th>
                                <th>Status Canal</th>
                                <th style="text-align: right;">Ações</th>
                            </tr>
                        </thead>
                        <tbody>
                            {% for msg in mensagens %}
                            <tr>
                                <td><b>{{msg[2]}}</b></td>
                                <td style="color: var(--text-secondary); font-weight: 600;">{{msg[3]}}</td>
                                <td style="max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #94a3b8;">{{msg[4]}}</td>
                                <td><span class="status-dot {{msg[5]}}">● {{msg[5]}}</span></td>
                                <td style="text-align: right; display: flex; gap: 8px; justify-content: flex-end;">
                                    <a href="/cliente/{{msg[3]}}" class="btn-action btn-talk">Interagir</a>
                                    <a href="/dashboard?editar_id={{msg[0]}}&pesquisa={{pesquisa}}&status={{filtro_status}}&limite={{limite}}&pagina={{pagina}}" class="btn-action">Editar</a>
                                    <a href="/deletar/{{msg[0]}}" class="btn-action btn-delete" onclick="return confirm('Expulsar registro permanente?')">X</a>
                                </td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>

                    {% if total_paginas > 1 %}
                    <div class="paginacao">
                        <a href="/dashboard?pesquisa={{pesquisa}}&status={{filtro_status}}&limite={{limite}}&pagina={{pagina - 1}}" class="btn-nav {% if pagina <= 1 %}disabled{% endif %}">🠰</a>
                        <span style="font-weight: 600;">{{pagina}} de {{total_paginas}}</span>
                        <a href="/dashboard?pesquisa={{pesquisa}}&status={{filtro_status}}&limite={{limite}}&pagina={{pagina + 1}}" class="btn-nav {% if pagina >= total_paginas %}disabled{% endif %}">🠲</a>
                    </div>
                    {% endif %}
                </div>

                <div style="display: flex; flex-direction: column; gap: 35px;">
                    <div class="premium-panel" style="background: linear-gradient(180deg, #0a0a0f 0%, #050508 100%);">
                        {% if msg_editando %}
                            <h3 style="margin: 0 0 20px 0; font-size: 16px; font-weight: 700;">Modificar Registro</h3>
                            <form method="POST" action="/editar/{{msg_editando[0]}}" style="display: flex; flex-direction: column; gap: 16px;">
                                <input type="text" name="nome" value="{{msg_editando[2]}}" required>
                                <input type="text" name="numero" value="{{msg_editando[3]}}" required>
                                <textarea name="mensagem" rows="3" required>{{msg_editando[4]}}</textarea>
                                <input type="email" name="email" value="{{msg_editando[7] or ''}}" placeholder="E-mail">
                                <input type="text" name="endereco" value="{{msg_editando[8] or ''}}" placeholder="Endereço">
                                <input class="money-mask" type="text" name="valor_fatura" value="{{msg_editando[9] or 0.0}}" placeholder="Valor Fatura">
                                <input class="date-mask" type="text" name="data_vencimento" value="{{msg_editando[10] or ''}}" placeholder="Vencimento (DD/MM/AAAA)">
                                <textarea name="observacoes" rows="3" placeholder="Observa??es internas">{{msg_editando[11] or ''}}</textarea>
                                <select name="status">
                                    <option {% if msg_editando[5] == 'Lead' %}selected{% endif %}>Lead</option>
                                    <option {% if msg_editando[5] == 'Cliente' %}selected{% endif %}>Cliente</option>
                                    <option {% if msg_editando[5] == 'Dúvida' %}selected{% endif %}>Dúvida</option>
                                    <option {% if msg_editando[5] == 'Pós-venda' %}selected{% endif %}>Pós-venda</option>
                                    <option {% if msg_editando[5] == 'Encerrado' %}selected{% endif %}>Encerrado</option>
                                </select>
                                <button type="submit">Atualizar Metadados</button>
                                <a href="/dashboard" style="text-align: center; color: var(--text-secondary); font-size:13px; text-decoration:none; font-weight:600;">Abortar Operação</a>
                            </form>
                        {% else %}
                            <h3 style="margin: 0 0 20px 0; font-size: 16px; font-weight: 700;">Injetar Evento WhatsApp</h3>
                            <form method="POST" action="/cadastrar" style="display: flex; flex-direction: column; gap: 16px;">
                                <input type="text" name="nome" required placeholder="Nome Completo">
                                <input type="text" name="numero" required placeholder="Código (Ex: 5531999999999)">
                                <textarea name="mensagem" rows="3" required placeholder="Mensagem recebida para simulação operacional..."></textarea>
                                <input type="email" name="email" placeholder="E-mail (Opcional)">
                                <input type="text" name="endereco" placeholder="Endereço (Opcional)">
                                <input class="money-mask" type="text" name="valor_fatura" placeholder="Valor da Fatura (Ex: 150,00)">
                                <input class="date-mask" type="text" name="data_vencimento" placeholder="Vencimento (DD/MM/AAAA)">
                                <textarea name="observacoes" rows="3" placeholder="Observa??es internas"></textarea>
                                <select name="status">
                                    <option>Lead</option>
                                    <option>Cliente</option>
                                    <option>Dúvida</option>
                                    <option>Pós-venda</option>
                                    <option>Encerrado</option>
                                </select>
                                <button type="submit">Injetar Novo Pacote</button>
                            </form>
                        {% endif %}
                    </div>

                    <div class="premium-panel">
                        <h3 style="text-align: center; font-size: 12px; color: var(--text-secondary); text-transform:uppercase; letter-spacing:1px; margin: 0 0 20px 0; font-weight:700;">Distribuição Volumétrica</h3>
                        <div style="display: flex; justify-content: center; align-items: center; margin-top: 15px; padding: 10px;"><canvas id="statusChart"></canvas></div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        const ctx = document.getElementById('statusChart').getContext('2d');
        new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: ['Leads', 'Clientes', 'Dúvidas', 'Encerrados'],
                datasets: [{
                    data: [{{ leads }}, {{ clientes }}, {{ duvidas }}, {{ encerrados }}],
                    backgroundColor: ['#60a5fa', '#34d399', '#fbbf24', '#f87171'],
                    borderColor: '#08080c',
                    borderWidth: 4
                }]
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                cutout: '80%'
            }
        });
        document.querySelectorAll('.date-mask').forEach((input) => {
            input.addEventListener('input', () => {
                let value = input.value.replace(/\\D/g, '').slice(0, 8);
                if (value.length > 4) value = value.replace(/(\\d{2})(\\d{2})(\\d+)/, '$1/$2/$3');
                else if (value.length > 2) value = value.replace(/(\\d{2})(\\d+)/, '$1/$2');
                input.value = value;
            });
        });
        document.querySelectorAll('.money-mask').forEach((input) => {
            input.addEventListener('input', () => {
                let value = input.value.replace(/[^\\d,\\.]/g, '').replace(',', '.');
                const parts = value.split('.');
                if (parts.length > 2) value = parts.shift() + '.' + parts.join('');
                input.value = value;
            });
        });
    </script>
</body>
</html>
"""

HTML_QRCODE = """
<!DOCTYPE html>
<html>
<head>
    <title>Conectar WhatsApp — ZapCRM</title>
    {{ css_compartilhado | safe }}
    <style>
        body { display: flex; justify-content: center; align-items: center; height: 100vh; background: #000; }
        .qr-panel { background: var(--bg-card); border: 1px solid var(--border-color); padding: 40px; border-radius: 24px; max-width: 450px; text-align: center; box-shadow: 0 20px 40px rgba(0,0,0,0.5); }
        .qr-box { background: #fff; padding: 16px; border-radius: 16px; display: inline-block; margin: 25px 0; }
        .qr-box img { display: block; width: 220px; height: 220px; }
    </style>
</head>
<body>
    <div class="qr-panel">
        <h2 style="margin:0; font-weight:800; letter-spacing:-1px;">Vincular Dispositivo Celular</h2>
        <p style="color:var(--text-secondary); font-size:14px; margin-top:8px; line-height:1.5;">Abra o WhatsApp no seu smartphone, acesse "Aparelhos Conectados" e aponte a câmera para ler o QR Code de autenticação.</p>
        
        <div class="qr-box">
            <img src="https://api.qrserver.com/v1/create-qr-code/?size=220x220&data=https://zapcrm-premium-integration-successful&color=000000" alt="WhatsApp QR">
        </div>
        
        <div style="font-size:12px; color:var(--text-secondary); margin-bottom:25px; font-weight:600; display:flex; align-items:center; justify-content:center; gap:6px;">
            <span style="color:var(--accent); animation: pulse 1.5s infinite;">●</span> Sincronizando túnel seguro em tempo real...
        </div>
        
        <form method="POST" action="/conectar-qr">
            <button type="submit" style="width:100%;">Confirmar Conexão do Aparelho 📱</button>
        </form>
        <a href="/dashboard" style="display:block; text-align:center; margin-top:16px; color:var(--text-secondary); text-decoration:none; font-size:13px; font-weight:600;">Voltar ao Painel</a>
    </div>
</body>
</html>
"""

HTML_MENSAGENS_UNICAS = """
<!DOCTYPE html>
<html>
<head>
    <title>Mensagem Única — ZapCRM</title>
    {{ css_compartilhado | safe }}
</head>
<body>
    <div class="app-layout">
        {{ sidebar_html | safe }}
        <div class="main-content">
            <div class="premium-panel" style="max-width: 600px; margin: 40px auto;">
                <h2 style="margin-top:0; font-weight:800; letter-spacing:-1px;">Disparar Nova Mensagem Única</h2>
                <p style="color:var(--text-secondary); font-size:14px; margin-bottom:30px;">Inicie um chat com um número de WhatsApp que ainda não consta na sua lista de interações.</p>
                
                <form method="POST" action="/mensagens-unicas" style="display: flex; flex-direction: column; gap: 20px;">
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Nome do Lead/Contato</label>
                        <input type="text" name="nome" placeholder="Ex: João da Silva" required style="width:100%;">
                    </div>
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Número do WhatsApp (Com DDI + DDD)</label>
                        <input type="text" name="numero" placeholder="Ex: 5531988887777" required style="width:100%;">
                    </div>
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Mensagem Inicial de Abertura</label>
                        <textarea name="mensagem" rows="4" placeholder="Olá, tudo bem? Notei seu interesse no nosso produto..." required style="width:100%;"></textarea>
                    </div>
                    
                    <button type="submit" style="margin-top: 10px;">Abrir Canal e Redirecionar Chat 🚀</button>
                </form>
            </div>
            <div class="premium-panel" style="max-width: 600px; margin: 28px auto;">
                <h2 style="margin-top:0; font-weight:800; letter-spacing:-1px;">Disparo por Grupo</h2>
                <p style="color:var(--text-secondary); font-size:14px; margin-bottom:30px;">Envie uma mensagem para todos os contatos de uma fase do funil. A automa??o real do WhatsApp entra na fun??o <b>enviar_whatsapp</b>.</p>
                <form method="POST" action="/mensagens-grupo" style="display:flex; flex-direction:column; gap:20px;">
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Status / fase</label>
                        <select name="status" required style="width:100%;">
                            <option>Numeros especificos</option>
                            {% for status in status_opcoes %}
                                <option>{{status}}</option>
                            {% endfor %}
                        </select>
                    </div>
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Numeros especificos</label>
                        <textarea name="numeros" rows="3" placeholder="Opcional: um numero por linha, separados por virgula ou espaco. Ex: 5531999999999" style="width:100%;"></textarea>
                    </div>
                    <div>
                        <label style="display:block; font-size:12px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:8px;">Mensagem para o grupo</label>
                        <textarea name="mensagem" rows="4" placeholder="Digite a notifica??o que ser? enviada para esse grupo..." required style="width:100%;"></textarea>
                    </div>
                    <button type="submit">Enviar para Grupo</button>
                </form>
            </div>
        </div>
    </div>
</body>
</html>
"""

HTML_CRM = """
<!DOCTYPE html>
<html>
<head>
    <title>CRM de Contatos — ZapCRM</title>
    {{ css_compartilhado | safe }}
    <style>
        .crm-grid { display: grid; grid-template-columns: 360px 1fr; gap: 28px; align-items: start; }
        .crm-list { display: flex; flex-direction: column; gap: 10px; max-height: calc(100vh - 245px); overflow-y: auto; padding-right: 4px; }
        .contact-row { display: block; text-decoration: none; color: #fff; padding: 14px; border: 1px solid var(--border-color); border-radius: 12px; background: #050508; }
        .contact-row:hover, .contact-row.active { border-color: var(--accent); background: rgba(16, 185, 129, 0.05); }
        .contact-name { font-weight: 800; font-size: 14px; margin-bottom: 4px; }
        .contact-meta { color: var(--text-secondary); font-size: 12px; display: flex; justify-content: space-between; gap: 10px; }
        .form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
        .form-grid label, .full-field label { display:block; font-size:11px; font-weight:700; text-transform:uppercase; color:var(--text-secondary); margin-bottom:7px; }
        .form-grid input, .form-grid select, .full-field textarea { width: 100%; }
        .full-field { margin-top: 16px; }
        .empty-state { border: 1px dashed var(--border-color); border-radius: 16px; padding: 40px; color: var(--text-secondary); text-align: center; }
        @media (max-width: 980px) { .crm-grid { grid-template-columns: 1fr; } .crm-list { max-height: 360px; } }
    </style>
</head>
<body>
    <div class="app-layout">
        {{ sidebar_html | safe }}
        <div class="main-content">
            <div class="top-bar" style="display:flex; justify-content:space-between; align-items:center; margin-bottom:30px;">
                <h2 style="margin:0; font-weight:800; letter-spacing:-1px;">CRM de Contatos</h2>
                <a href="/dashboard" class="btn-prime" style="background:#fff;">Voltar ao Painel</a>
            </div>

            <div class="crm-grid">
                <div class="premium-panel">
                    <form method="GET" action="/crm" style="display:flex; flex-direction:column; gap:12px; margin-bottom:18px;">
                        <input type="text" name="pesquisa" value="{{pesquisa}}" placeholder="Buscar por nome, número, email, endereço ou nota">
                        <select name="status" onchange="this.form.submit()">
                            <option {% if filtro_status == 'Todos' %}selected{% endif %}>Todos</option>
                            {% for status in status_opcoes %}
                                <option {% if filtro_status == status %}selected{% endif %}>{{status}}</option>
                            {% endfor %}
                        </select>
                    </form>
                    <div class="crm-list">
                        {% for contato in contatos %}
                            <a class="contact-row {% if contato_selecionado and contato[3] == contato_selecionado[3] %}active{% endif %}" href="/crm?numero={{contato[3]}}&pesquisa={{pesquisa}}&status={{filtro_status}}">
                                <div class="contact-name">{{contato[2]}}</div>
                                <div class="contact-meta"><span>{{contato[3]}}</span><span>{{contato[5]}}</span></div>
                            </a>
                        {% else %}
                            <div class="empty-state">Nenhum contato encontrado.</div>
                        {% endfor %}
                    </div>
                </div>

                <div class="premium-panel">
                    {% if contato_selecionado %}
                        <form method="POST" action="/crm/{{contato_selecionado[3]}}/salvar">
                            <input type="hidden" name="pesquisa" value="{{pesquisa}}">
                            <input type="hidden" name="filtro_status" value="{{filtro_status}}">
                            <div class="form-grid">
                                <div><label>Nome</label><input type="text" name="nome" value="{{contato_selecionado[2]}}" required></div>
                                <div><label>Número</label><input type="text" value="{{contato_selecionado[3]}}" disabled></div>
                                <div><label>E-mail</label><input type="email" name="email" value="{{contato_selecionado[7] or ''}}"></div>
                                <div><label>Status</label><select name="status">{% for status in status_opcoes %}<option {% if contato_selecionado[5] == status %}selected{% endif %}>{{status}}</option>{% endfor %}</select></div>
                                <div><label>Valor da Fatura</label><input class="money-mask" type="text" name="valor_fatura" value="{{'%.2f'|format(contato_selecionado[9] or 0)}}"></div>
                                <div><label>Vencimento</label><input class="date-mask" type="text" name="data_vencimento" value="{{contato_selecionado[10] or ''}}" placeholder="DD/MM/AAAA"></div>
                            </div>
                            <div class="full-field"><label>Endereço</label><textarea name="endereco" rows="2">{{contato_selecionado[8] or ''}}</textarea></div>
                            <div class="full-field"><label>Observações internas</label><textarea name="observacoes" rows="6" placeholder="Notas, acordos, contexto da cobrança, preferências e próximos passos...">{{contato_selecionado[11] or ''}}</textarea></div>
                            <div style="display:flex; gap:12px; margin-top:18px; justify-content:flex-end;">
                                <a href="/cliente/{{contato_selecionado[3]}}" class="btn-action btn-talk">Abrir Chat</a>
                                <button type="submit">Salvar Ficha</button>
                            </div>
                        </form>
                    {% else %}
                        <div class="empty-state">Selecione um contato para editar a ficha.</div>
                    {% endif %}
                </div>
            </div>
        </div>
    </div>
    <script>
        document.querySelectorAll('.date-mask').forEach((input) => {
            input.addEventListener('input', () => {
                let value = input.value.replace(/\\D/g, '').slice(0, 8);
                if (value.length > 4) value = value.replace(/(\\d{2})(\\d{2})(\\d+)/, '$1/$2/$3');
                else if (value.length > 2) value = value.replace(/(\\d{2})(\\d+)/, '$1/$2');
                input.value = value;
            });
        });
        document.querySelectorAll('.money-mask').forEach((input) => {
            input.addEventListener('input', () => {
                let value = input.value.replace(/[^\\d,\\.]/g, '').replace(',', '.');
                const parts = value.split('.');
                if (parts.length > 2) value = parts.shift() + '.' + parts.join('');
                input.value = value;
            });
        });
    </script>
</body>
</html>
"""

HTML_DETALHES_CLIENTE = """
<!DOCTYPE html>
<html>
<head>
    <title>Linha do Tempo — {{cliente_nome}}</title>
    {{ css_compartilhado | safe }}
    <style>
        body { padding: 30px 4%; display: flex; flex-direction: column; align-items: center; background: #000; min-height: 100vh; }
        .btn-voltar { align-self: flex-start; color: var(--text-secondary); text-decoration: none; font-size: 13px; font-weight: 600; margin-bottom: 25px; display: inline-flex; align-items: center; gap: 8px; border: 1px solid var(--border-color); padding: 10px 18px; border-radius: 12px; background: #050508; }
        .btn-voltar:hover { color: #fff; border-color: var(--border-hover); }
        
        .chat-container { background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 24px; width: 100%; max-width: 880px; height: 80vh; display: flex; flex-direction: column; overflow: hidden; }
        .chat-header { padding: 22px 30px; border-bottom: 1px solid var(--border-color); display: flex; justify-content: space-between; align-items: center; background: #0b0b11; }
        .chat-header h3 { margin: 0; font-size: 20px; font-weight: 800; letter-spacing: -0.5px; }
        .chat-header p { margin: 4px 0 0 0; font-size: 13px; color: var(--text-secondary); }
        
        .chat-scroller { flex: 1; padding: 30px; overflow-y: auto; display: flex; flex-direction: column; gap: 20px; background: #020204; }
        
        .bubble { max-width: 70%; padding: 16px 20px; border-radius: 16px; font-size: 14px; line-height: 1.6; color: #e2e8f0; background: #0b0b12; border: 1px solid var(--border-color); align-self: flex-start; }
        .bubble .sender { font-size: 10px; font-weight: 800; color: #60a5fa; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 1px; }
        .bubble .time { font-size: 10px; color: var(--text-secondary); text-align: right; margin-top: 8px; }
        
        .bubble.me { align-self: flex-end; background: #0b1914; border-color: rgba(16, 185, 129, 0.25); }
        .bubble.me .sender { color: var(--accent); }
        
        .footer-input { padding: 24px 30px; border-top: 1px solid var(--border-color); background: #0b0b11; }
        .footer-input textarea { width: 100%; height: 65px; resize: none; margin-bottom: 16px; padding: 14px 18px; border-radius: 12px; font-size: 14px; box-sizing: border-box; }
        .actions-row { display: flex; justify-content: flex-end; gap: 14px; }
        .btn-sim { background: transparent; color: #60a5fa; border: 1px solid rgba(96, 165, 250, 0.2); padding: 14px 22px; border-radius: 12px; font-weight: 700; cursor: pointer; }
        .btn-sim:hover { background: rgba(96, 165, 250, 0.08); border-color: #60a5fa; }
    </style>
</head>
<body>
    <div class="app-layout" style="width:100%; max-width:1200px; min-height:unset;">
        <div style="width:100%;">
            <a href="/dashboard" class="btn-voltar">🠰 Retornar ao Centro de Controle</a>
            <div class="chat-container">
                <div class="chat-header">
                    <div>
                        <h3>{{cliente_nome}}</h3>
                        <p>ID Canal: {{cliente_numero}}</p>
                    </div>
                    <form method="POST" action="/cliente/{{cliente_numero}}/status" id="fastStatus">
                        <select name="novo_status" onchange="document.getElementById('fastStatus').submit()" style="padding: 8px 16px; font-size:13px; font-weight: 600;">
                            <option {% if atual_status == 'Lead' %}selected{% endif %}>Lead</option>
                            <option {% if atual_status == 'Cliente' %}selected{% endif %}>Cliente</option>
                            <option {% if atual_status == 'Dúvida' %}selected{% endif %}>Dúvida</option>
                            <option {% if atual_status == 'Pós-venda' %}selected{% endif %}>Pós-venda</option>
                            <option {% if atual_status == 'Encerrado' %}selected{% endif %}>Encerrado</option>
                        </select>
                    </form>
                </div>
                <div class="chat-scroller">
                    {% for msg in historico %}
                        <div class="bubble {% if msg[5] == 'Empresa' or msg[2] == 'Empresa' %}me{% endif %}">
                            <div class="sender">{% if msg[5] == 'Empresa' or msg[2] == 'Empresa' %}Console Interno (Você){% else %}{{msg[2]}}{% endif %}</div>
                            <div>{{msg[4]}}</div>
                            <div class="time">{{msg[6]}}</div>
                        </div>
                    {% endfor %}
                </div>
                <div class="footer-input">
                    <form method="POST" action="/cliente/{{cliente_numero}}/enviar">
                        <textarea name="mensagem" placeholder="Injetar resposta do operador ou simular envio do cliente..." required></textarea>
                        <div class="actions-row">
                            <button type="submit" name="remetente" value="cliente" class="btn-sim">Simular Input Cliente</button>
                            <button type="submit" name="remetente" value="empresa">Transmitir Resposta</button>
                        </div>
                    </form>
                </div>
            </div>
        </div>
    </div>
    <script>
        const scroll = document.querySelector('.chat-scroller');
        scroll.scrollTop = scroll.scrollHeight;
    </script>
</body>
</html>
"""

HTML_CONFIGURACOES = """
<!DOCTYPE html>
<html>
<head>
    <title>Configurações — ZapCRM</title>
    {{ css_compartilhado | safe }}
    <style>
        .meta-row { display: flex; justify-content: space-between; padding: 16px 0; border-bottom: 1px solid var(--border-color); font-size: 14px; }
        .meta-label { color: var(--text-secondary); font-weight: 500; }
        .meta-value { font-weight: 600; color: #fff; }
    </style>
</head>
<body>
    <div class="app-layout">
        {{ sidebar_html | safe }}
        <div class="main-content">
            <h2 style="font-weight:800; letter-spacing:-1px; margin-bottom:30px;">Configurações do Ecossistema</h2>
            
            <div style="display:grid; grid-template-columns: 1fr 1fr; gap:35px;">
                <div class="premium-panel">
                    <h3 style="margin-top:0; margin-bottom:20px; font-size:16px;">Perfil da Conta</h3>
                    <form method="POST" action="/configuracoes/perfil" style="display:flex; flex-direction:column; gap:16px;">
                        <div>
                            <label style="display:block; font-size:11px; font-weight:700; color:var(--text-secondary); margin-bottom:6px; text-transform:uppercase;">Nome da Empresa / Operador</label>
                            <input type="text" name="nome" value="{{session['usuario_nome']}}" required style="width:100%;">
                        </div>
                        <button type="submit">Salvar Alterações</button>
                    </form>
                </div>
                
                <div class="premium-panel">
                    <h3 style="margin-top:0; margin-bottom:20px; font-size:16px;">Tokens e Integração API</h3>
                    <div class="meta-row"><span class="meta-label">ID da Instância SaaS</span><span class="meta-value">inst_83b281aa09</span></div>
                    <div class="meta-row"><span class="meta-label">Webhook Endpoint</span><span class="meta-value" style="color:var(--accent);">https://api.zapcrm.saas/v1/webhook</span></div>
                    <div class="meta-row" style="border:none;"><span class="meta-label">Master Token</span><span class="meta-value" style="font-family:monospace; color:#fbbf24;">{{ token_secreto }}</span></div>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
"""

# =========================
# ROTAS DO FLASK
# =========================
@app.route("/")
def index():
    return render_template_string(HTML_LANDING_PAGE)

@app.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        email = request.form.get("email")
        senha = request.form.get("senha")
        try:
            conn = conectar_banco(); cursor = conn.cursor()
            cursor.execute("SELECT * FROM usuarios WHERE email = ?", (email,))
            usuario = cursor.fetchone(); conn.close()
        except sqlite3.Error as erro:
            tratar_erro_banco(erro, "login")
            usuario = None
        if usuario and check_password_hash(usuario[3], senha):
            session["usuario_id"], session["usuario_nome"] = usuario[0], usuario[1]
            return redirect(url_for("dashboard"))
        erro = "Credenciais inválidas para o ecossistema SaaS."
        
    return render_template_string(HTML_LOGIN, css_compartilhado=CSS_COMPARTILHADO, erro=erro)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/dashboard")
def dashboard():
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    pesquisa = request.args.get("pesquisa", "")
    filtro_status = request.args.get("status", "Todos")
    editar_id = request.args.get("editar_id")
    limite = int(request.args.get("limite", 10))
    pagina = int(request.args.get("pagina", 1))

    mensagens, total_filtrado = buscar_mensagens_paginado(uid, pesquisa, filtro_status, limite, pagina)
    total_paginas = math.ceil(total_filtrado / limite) if total_filtrado > 0 else 1

    msg_editando = None
    if editar_id: msg_editando = buscar_mensagem_por_id(uid, editar_id)

    try:
        conn = conectar_banco()
        total_geral = conn.execute("SELECT COUNT(DISTINCT numero) FROM mensagens WHERE usuario_id=?", (uid,)).fetchone()[0]
        conn.close()
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "total geral")
        total_geral = 0

    sidebar_html = render_template_string(SIDEBAR_JINJA, aba_ativa='dashboard', whatsapp_conectado=session.get("whatsapp_conectado", False))
    
    return render_template_string(
        HTML_DASHBOARD_PROTEGIDA,
        css_compartilhado=CSS_COMPARTILHADO,
        sidebar_html=sidebar_html,
        leads=contar_status(uid, "Lead"),
        clientes=contar_status(uid, "Cliente"),
        duvidas=contar_status(uid, "Dúvida"),
        encerrados=contar_status(uid, "Encerrado"),
        mensagens=mensagens, 
        pesquisa=pesquisa, 
        filtro_status=filtro_status, 
        limite=limite, 
        pagina=pagina, 
        total_paginas=total_paginas, 
        total_geral=total_geral,
        msg_editando=msg_editando
    )

@app.route("/mensagens-unicas", methods=["GET", "POST"])
def mensagens_unicas():
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    
    if request.method == "POST":
        nome = request.form.get("nome")
        numero = request.form.get("numero")
        mensagem = request.form.get("mensagem")
        
        enviar_whatsapp(numero, mensagem)
        enviar_whatsapp(numero, mensagem)
        inserir_mensagem(uid, nome, numero, mensagem=mensagem, status="Lead")
        return redirect(f"/cliente/{numero}")
        
    sidebar_html = render_template_string(SIDEBAR_JINJA, aba_ativa='unicas', whatsapp_conectado=session.get("whatsapp_conectado", False))
    return render_template_string(HTML_MENSAGENS_UNICAS, css_compartilhado=CSS_COMPARTILHADO, sidebar_html=sidebar_html, status_opcoes=STATUS_OPCOES)

@app.route("/mensagens-grupo", methods=["POST"])
def mensagens_grupo():
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    status = request.form.get("status", "Lead")
    mensagem = request.form.get("mensagem", "").strip()
    numeros_texto = request.form.get("numeros", "")
    numeros_especificos = [
        item.strip()
        for item in numeros_texto.replace(",", "\n").replace(";", "\n").replace(" ", "\n").splitlines()
        if item.strip()
    ]
    if not mensagem:
        return redirect(url_for("mensagens_unicas"))

    destinos = []
    if status in STATUS_OPCOES:
        destinos = [(contato[3], contato) for contato in buscar_contatos_crm(uid, status=status)]

    numeros_ja_incluidos = {numero for numero, _ in destinos}
    for numero in numeros_especificos:
        if numero not in numeros_ja_incluidos:
            contato = buscar_contato_por_numero(uid, numero)
            destinos.append((numero, contato))
            numeros_ja_incluidos.add(numero)

    for numero, contato in destinos:
        status_contato = contato[5] if contato else "Lead"
        if enviar_whatsapp(numero, mensagem):
            inserir_mensagem(
                uid, "Empresa", numero, mensagem, status_contato,
                email=(contato[7] or "") if contato else "",
                endereco=(contato[8] or "") if contato else "",
                valor_fatura=(contato[9] or 0.0) if contato else 0.0,
                data_vencimento=(contato[10] or "") if contato else "",
                observacoes=(contato[11] or "") if contato else ""
            )
    return redirect(url_for("mensagens_unicas"))

@app.route("/crm")
def crm():
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    pesquisa = request.args.get("pesquisa", "")
    filtro_status = request.args.get("status", "Todos")
    numero = request.args.get("numero")
    contatos = buscar_contatos_crm(uid, pesquisa, filtro_status)
    contato_selecionado = buscar_contato_por_numero(uid, numero) if numero else (contatos[0] if contatos else None)
    sidebar_html = render_template_string(SIDEBAR_JINJA, aba_ativa='crm', whatsapp_conectado=session.get("whatsapp_conectado", False))
    return render_template_string(
        HTML_CRM,
        css_compartilhado=CSS_COMPARTILHADO,
        sidebar_html=sidebar_html,
        contatos=contatos,
        contato_selecionado=contato_selecionado,
        pesquisa=pesquisa,
        filtro_status=filtro_status,
        status_opcoes=STATUS_OPCOES
    )

@app.route("/crm/<string:numero>/salvar", methods=["POST"])
def crm_salvar(numero):
    if "usuario_id" not in session: return redirect(url_for("login"))
    atualizar_contato_por_numero(session["usuario_id"], numero, preparar_dados_contato(request.form))
    pesquisa = request.form.get("pesquisa", "")
    filtro_status = request.form.get("filtro_status", "Todos")
    return redirect(url_for("crm", numero=numero, pesquisa=pesquisa, status=filtro_status))

@app.route("/configuracoes")
def configuracoes():
    if "usuario_id" not in session: return redirect(url_for("login"))
    token_falso = "sk_live_" + "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=32))
    
    sidebar_html = render_template_string(SIDEBAR_JINJA, aba_ativa='config', whatsapp_conectado=session.get("whatsapp_conectado", False))
    return render_template_string(HTML_CONFIGURACOES, css_compartilhado=CSS_COMPARTILHADO, sidebar_html=sidebar_html, token_secreto=token_falso)

@app.route("/configuracoes/perfil", methods=["POST"])
def configuracoes_perfil():
    if "usuario_id" not in session: return redirect(url_for("login"))
    novo_nome = request.form.get("nome")
    uid = session["usuario_id"]
    
    try:
        conn = conectar_banco()
        conn.execute("UPDATE usuarios SET nome = ? WHERE id = ?", (novo_nome, uid))
        conn.commit(); conn.close()
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "perfil")
    
    session["usuario_nome"] = novo_nome
    return redirect(url_for("configuracoes"))

@app.route("/qrcode")
def qrcode_page():
    if "usuario_id" not in session: return redirect(url_for("login"))
    return render_template_string(HTML_QRCODE, css_compartilhado=CSS_COMPARTILHADO)

@app.route("/conectar-qr", methods=["POST"])
def conectar_qr():
    if "usuario_id" not in session: return redirect(url_for("login"))
    session["whatsapp_conectado"] = True
    return redirect(url_for("dashboard"))

@app.route("/desconectar-qr")
def desconectar_qr():
    if "usuario_id" not in session: return redirect(url_for("login"))
    session["whatsapp_conectado"] = False
    return redirect(url_for("dashboard"))

@app.route("/cadastrar", methods=["POST"])
def cadastrar():
    if "usuario_id" not in session: return redirect(url_for("login"))
    dados = preparar_dados_contato(request.form)
    
    inserir_mensagem(
        session["usuario_id"], 
        dados["nome"], 
        request.form.get("numero"), 
        request.form.get("mensagem"), 
        dados["status"],
        email=dados["email"],
        endereco=dados["endereco"],
        valor_fatura=dados["valor_fatura"],
        data_vencimento=dados["data_vencimento"],
        observacoes=dados["observacoes"]
    )
    return redirect(url_for("dashboard"))

@app.route("/editar/<int:id_mensagem>", methods=["POST"])
def editar(id_mensagem):
    if "usuario_id" not in session: return redirect(url_for("login"))
    dados = preparar_dados_contato(request.form)
    
    try:
        conn = conectar_banco(); cursor = conn.cursor()
        cursor.execute("""
            UPDATE mensagens 
            SET nome=?, numero=?, mensagem=?, status=?, email=?, endereco=?, valor_fatura=?, data_vencimento=?, observacoes=? 
            WHERE id=? AND usuario_id=?
        """, (
            dados["nome"],
            request.form.get("numero"),
            request.form.get("mensagem"),
            dados["status"],
            dados["email"],
            dados["endereco"],
            dados["valor_fatura"],
            dados["data_vencimento"],
            dados["observacoes"],
            id_mensagem, 
            session["usuario_id"]
        ))
        conn.commit(); conn.close()
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "edição de mensagem")
    return redirect(url_for("dashboard"))

@app.route("/deletar/<int:id_mensagem>")
def deletar(id_mensagem):
    if "usuario_id" not in session: return redirect(url_for("login"))
    try:
        conn = conectar_banco(); cursor = conn.cursor()
        cursor.execute("DELETE FROM mensagens WHERE id = ? AND usuario_id = ?", (id_mensagem, session["usuario_id"]))
        conn.commit(); conn.close()
    except sqlite3.Error as erro:
        tratar_erro_banco(erro, "exclusão de mensagem")
    return redirect(url_for("dashboard"))

@app.route("/cliente/<string:numero>")
def tela_cliente(numero):
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    historico = buscar_historico_cliente(uid, numero)
    if not historico: return redirect(url_for("dashboard"))
    cliente_nome = "Cliente"
    for msg in reversed(historico):
        if msg[2] != "Empresa": cliente_nome = msg[2]; break
    return render_template_string(HTML_DETALHES_CLIENTE, css_compartilhado=CSS_COMPARTILHADO, historico=historico, cliente_nome=cliente_nome, cliente_numero=numero, atual_status=historico[-1][5])

@app.route("/cliente/<string:numero>/status", methods=["POST"])
def mudar_status_rapido(numero):
    if "usuario_id" not in session: return redirect(url_for("login"))
    atualizar_status_por_numero(session["usuario_id"], numero, request.form.get("novo_status"))
    return redirect(f"/cliente/{numero}")

@app.route("/cliente/<string:numero>/enviar", methods=["POST"])
def simular_mensagem_cliente(numero):
    if "usuario_id" not in session: return redirect(url_for("login"))
    uid = session["usuario_id"]
    mensagem, remetente_tipo = request.form.get("mensagem"), request.form.get("remetente")
    historico = buscar_historico_cliente(uid, numero)
    contato_atual = historico[-1] if historico else None
    status_atual = contato_atual[5] if contato_atual else "Lead"
    nome_cliente = "Cliente"
    for msg in reversed(historico):
        if msg[2] != "Empresa": nome_cliente = msg[2]; break
    remetente_final = "Empresa" if remetente_tipo == "empresa" else nome_cliente
    
    if remetente_tipo == "empresa":
        enviar_whatsapp(numero, mensagem)
    inserir_mensagem(
        uid, remetente_final, numero, mensagem, status_atual,
        email=contato_atual[7] if contato_atual else "",
        endereco=contato_atual[8] if contato_atual else "",
        valor_fatura=contato_atual[9] if contato_atual else 0.0,
        data_vencimento=contato_atual[10] if contato_atual else "",
        observacoes=contato_atual[11] if contato_atual else ""
    )
    return redirect(f"/cliente/{numero}")

if __name__ == "__main__":
    app.run(debug=True)
