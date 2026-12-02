"""Portal EaD simulado, usado na PoC de Computação em Nuvem e IoT.

Cada instância EC2 roda este app em um contêiner. Todas as instâncias falam
com o mesmo banco MySQL (RDS), então uma matrícula gravada por uma instância
aparece nas demais.
"""
import os
import re
import socket
import time

import pymysql
from flask import Flask, redirect, render_template, request, url_for, jsonify

app = Flask(__name__)

VERSION = os.getenv("APP_VERSION", "dev")
INSTANCE_ID = os.getenv("INSTANCE_ID", "local")
AZ = os.getenv("AZ", "local")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "admin"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "eadportal"),
    "charset": "utf8mb4",
    "connect_timeout": 5,
    "cursorclass": pymysql.cursors.DictCursor,
    "autocommit": True,
}

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS cursos (
        id INT AUTO_INCREMENT PRIMARY KEY,
        nome VARCHAR(120) NOT NULL UNIQUE,
        descricao VARCHAR(255) NOT NULL,
        carga_horaria INT NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS matriculas (
        id INT AUTO_INCREMENT PRIMARY KEY,
        curso_id INT NOT NULL,
        aluno VARCHAR(120) NOT NULL,
        email VARCHAR(160) NOT NULL,
        instancia VARCHAR(40) NOT NULL,
        criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (curso_id) REFERENCES cursos(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]

# INSERT IGNORE evita erro quando duas instâncias iniciam ao mesmo tempo.
SEED_SQL = "INSERT IGNORE INTO cursos (nome, descricao, carga_horaria) VALUES (%s, %s, %s)"
SEED = [
    ("Computação em Nuvem", "Fundamentos de IaaS, PaaS, redes virtuais e alta disponibilidade.", 60),
    ("Redes de Computadores", "Endereçamento IP, roteamento, VLANs e segurança de redes.", 60),
    ("Banco de Dados", "Modelagem relacional, SQL e administração de MySQL.", 60),
    ("Engenharia de Software", "Requisitos, arquitetura, testes e entrega contínua.", 80),
    ("Segurança da Informação", "Criptografia, controle de acesso e gestão de riscos.", 60),
]

_schema_ready = False


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def ensure_schema():
    """Cria as tabelas e os cursos de exemplo na primeira execução."""
    global _schema_ready
    if _schema_ready:
        return
    nome_banco = DB_CONFIG["database"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", nome_banco):
        raise ValueError("DB_NAME inválido")
    # Conecta sem escolher o banco, para criá-lo se ainda não existir.
    conn = pymysql.connect(**{**DB_CONFIG, "database": None})
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{nome_banco}` CHARACTER SET utf8mb4")
            cur.execute(f"USE `{nome_banco}`")
            for stmt in SCHEMA:
                cur.execute(stmt)
            cur.executemany(SEED_SQL, SEED)
        _schema_ready = True
    finally:
        conn.close()


def zona_cor():
    """Azul para a zona 'a', verde para as demais, só para o efeito visual."""
    return "#1f4e79" if AZ.endswith("a") else "#2e7d32"


def contexto_base():
    return {
        "versao": VERSION,
        "instancia": INSTANCE_ID,
        "zona": AZ,
        "servidor": socket.gethostname(),
        "cor": zona_cor(),
    }


@app.route("/")
def index():
    ctx = contexto_base()
    try:
        ensure_schema()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, nome, descricao, carga_horaria FROM cursos ORDER BY nome")
                ctx["cursos"] = cur.fetchall()
                cur.execute("SELECT COUNT(*) AS total FROM matriculas")
                ctx["total_matriculas"] = cur.fetchone()["total"]
                cur.execute(
                    "SELECT m.aluno, c.nome AS curso, m.instancia, m.criado_em "
                    "FROM matriculas m JOIN cursos c ON c.id = m.curso_id "
                    "ORDER BY m.id DESC LIMIT 8"
                )
                ctx["recentes"] = cur.fetchall()
        finally:
            conn.close()
        ctx["erro_banco"] = False
    except Exception as exc:  # banco indisponível: a página continua de pé
        app.logger.error("Falha ao acessar o banco: %s", exc)
        ctx.update({"cursos": [], "total_matriculas": 0, "recentes": [], "erro_banco": True})
    ctx["ok"] = request.args.get("ok")
    ctx["erro"] = request.args.get("erro")
    return render_template("index.html", **ctx)


@app.route("/matricula", methods=["POST"])
def matricula():
    aluno = (request.form.get("aluno") or "").strip()
    email = (request.form.get("email") or "").strip()
    curso_id = request.form.get("curso_id") or ""
    if not aluno or "@" not in email or not curso_id.isdigit():
        return redirect(url_for("index", erro="Preencha nome, e-mail válido e curso."))
    try:
        ensure_schema()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO matriculas (curso_id, aluno, email, instancia) VALUES (%s, %s, %s, %s)",
                    (int(curso_id), aluno[:120], email[:160], INSTANCE_ID[:40]),
                )
        finally:
            conn.close()
    except Exception as exc:
        app.logger.error("Falha ao gravar matrícula: %s", exc)
        return redirect(url_for("index", erro="Não foi possível gravar a matrícula agora."))
    return redirect(url_for("index", ok="Matrícula registrada."))


@app.route("/saude")
def saude():
    """Health check do ALB: raso de propósito, não consulta o banco.

    Se dependesse do MySQL, uma falha do banco faria o ALB marcar todas as
    instâncias como doentes e derrubaria o site inteiro sem necessidade.
    """
    return "ok", 200


@app.route("/saude/db")
def saude_db():
    """Verificação profunda, só para demonstração e diagnóstico."""
    inicio = time.time()
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        return jsonify({"banco": "indisponivel", "erro": str(exc)}), 503
    return jsonify({"banco": "ok", "latencia_ms": round((time.time() - inicio) * 1000, 1)})


@app.route("/info")
def info():
    return jsonify(
        {
            "versao": VERSION,
            "instancia": INSTANCE_ID,
            "zona": AZ,
            "servidor": socket.gethostname(),
        }
    )
