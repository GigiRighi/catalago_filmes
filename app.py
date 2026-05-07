import json
import uuid
import os
from functools import wraps

import re
from werkzeug.security import generate_password_hash, check_password_hash

from flask import Flask, request, jsonify, render_template, redirect, url_for, session
from psycopg2.extras import RealDictCursor
from database import get_connection
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY')

MASTER_USER = {
    "email": "admin@devflix.com",
    "senha": "12345678@"
}


def login_required(func):
    @wraps(func)
    def decorated_function(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return decorated_function


def mestre_required(func):

    @wraps(func)
    def decorated_function(*args, **kwargs):

        if "user" not in session:
            return redirect(url_for("login"))

        if session.get("tipo") != "mestre":

            return jsonify({
                "erro": "Apenas usuários mestres possuem acesso"
            }), 403

        return func(*args, **kwargs)

    return decorated_function

# ================= CONFIG UPLOAD =================
UPLOAD_FOLDER = os.path.join(app.static_folder, 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# cria pasta se não existir
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ================= ROTAS =================

@app.route('/api', methods=['GET'])
def home():
    return jsonify({"message": "API de catalogo de filmes"}), 200


@app.route('/ping', methods=['GET'])
def ping():
    conn = get_connection()
    if conn:
        conn.close()
    return jsonify({"message": "pong! API Rodando!"}), 200


# LISTAR FILMES
@app.route('/filmes', methods=['GET'])
@login_required
def listar_filmes():
    sql = "SELECT * FROM filmes"
    try:
        conn = get_connection()

        if conn is None:
            return jsonify({"erro": "falha na conexão com banco"}), 500

        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute(sql)
        filmes = cursor.fetchall()

        print('filmes----', filmes)

        conn.close()
        return render_template("index.html", filmes=filmes)

    except Exception as ex:
        print('erro: ', str(ex))
        return jsonify({"message": str(ex)}), 500


# NOVO FILME
@app.route("/novo", methods=["GET", "POST"])
@login_required
def novo_filme():
    sql = "INSERT INTO filmes (titulo, genero, ano, url_capa) VALUES (%s, %s, %s, %s)"

    try:
        if request.method == "POST":
            titulo = request.form["titulo"]
            genero = request.form["genero"]
            ano = request.form["ano"]

            file = request.files.get("capa")

            if not file or file.filename == "":
                return jsonify({"erro": "arquivo não enviado"}), 400

            if not allowed_file(file.filename):
                return jsonify({"erro": "formato inválido (use jpg, jpeg, png)"}), 400

            # nome seguro + único
            ext = file.filename.rsplit('.', 1)[1].lower()
            nome_arquivo = f"{uuid.uuid4()}.{ext}"
            #nome_arquivo = secure_filename(nome_arquivo)

            #caminho = f'{app.config['UPLOAD_FOLDER']}/{nome_arquivo}'

            caminho = os.path.join(UPLOAD_FOLDER, nome_arquivo)

            file.save(caminho)

            url_capa = f"uploads/{nome_arquivo}"  # salva caminho no banco

            params = [titulo, genero, ano, url_capa]

            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()
            conn.close()

            return redirect(url_for("listar_filmes"))

        return render_template("novo_filme.html")

    except Exception as ex:
        print('erro: ', str(ex))
        return jsonify({"message": str(ex)}), 500


# EDITAR FILME
@app.route("/editar/<int:id>", methods=["GET", "POST"])
@login_required
def editar_filme(id):
    try:
        conn = get_connection()

        if request.method == "POST":
            titulo = request.form["titulo"]
            genero = request.form["genero"]
            ano = request.form["ano"]

            file = request.files.get("capa")

            if file and allowed_file(file.filename):
                ext = file.filename.rsplit('.', 1)[1].lower()
                nome_arquivo = f"{uuid.uuid4()}.{ext}"
                nome_arquivo = secure_filename(nome_arquivo)

                caminho = os.path.join(app.config['UPLOAD_FOLDER'], nome_arquivo)
                file.save(caminho)

                url_capa = f"uploads/{nome_arquivo}"
            else:
                url_capa = request.form["url_capa"]

            sql_update = """
                UPDATE filmes 
                SET titulo = %s, genero = %s, ano = %s, url_capa = %s 
                WHERE id = %s
            """

            params = [titulo, genero, ano, url_capa, id]

            cursor = conn.cursor()
            cursor.execute(sql_update, params)
            conn.commit()
            conn.close()

            return redirect(url_for("listar_filmes"))

        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute("SELECT * FROM filmes WHERE id = %s", [id])
        filme = cursor.fetchone()
        conn.close()

        if filme is None:
            return redirect(url_for("listar_filmes"))

        return render_template("editar_filme.html", filme=filme)

    except Exception as ex:
        print('erro: ', str(ex))
        return jsonify({"message": str(ex)}), 500


# DELETAR
@app.route("/deletar/<int:id>", methods=["POST"])
@login_required
def deletar_filme(id):
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("DELETE FROM filmes WHERE id = %s", [id])
        conn.commit()
        conn.close()

        return redirect(url_for("listar_filmes"))

    except Exception as ex:
        print('erro: ', str(ex))
        return jsonify({"message": str(ex)}), 500


@app.route("/", methods=["GET", "POST"])
def login():

    try:

        if request.method == "POST":

            email = request.form["email"]

            password = request.form["password"]

            # LOGIN MESTRE FIXO
            if (
                email == MASTER_USER["email"]
                and
                password == MASTER_USER["senha"]
            ):

                session["user"] = email

                session["tipo"] = "mestre"

                return redirect(
                    url_for("listar_filmes")
                )

            # LOGIN NORMAL
            conn = get_connection()

            cursor = conn.cursor(
                cursor_factory=RealDictCursor
            )

            sql = """
                SELECT * FROM usuarios
                WHERE email = %s
            """

            cursor.execute(sql, [email])

            usuario = cursor.fetchone()

            conn.close()

            # usuário não encontrado
            if usuario is None:

                return render_template(
                    "login.html",
                    erro="Usuário não encontrado"
                )

            # verifica senha
            senha_correta = check_password_hash(
                usuario["senha"],
                password
            )

            if not senha_correta:

                return render_template(
                    "login.html",
                    erro="Senha incorreta"
                )

            # login OK
            session["user"] = usuario["email"]

            session["tipo"] = usuario["tipo"]

            return redirect(
                url_for("listar_filmes")
            )

        return render_template(
            "login.html",
            erro=None
        )

    except Exception as ex:

        print("erro:", str(ex))

        return jsonify({
            "message": str(ex)
        }), 500


@app.route("/cadastro", methods=["GET", "POST"])
@login_required
@mestre_required
def cadastro():

    try:

        if request.method == "POST":

            nome = request.form["nome"]

            email = request.form["email"]

            senha = request.form["senha"]

            tipo = request.form["tipo"]

            # mínimo 8 caracteres
            if len(senha) < 8:

                return render_template(
                    "cadastro.html",
                    erro="Senha deve possuir no mínimo 8 caracteres"
                )

            # caractere especial
            possui_especial = re.search(
                r'[!@#$%^&*(),.?":{}|<>]',
                senha
            )

            if not possui_especial:

                return render_template(
                    "cadastro.html",
                    erro="Senha deve possuir caractere especial"
                )

            conn = get_connection()

            cursor = conn.cursor(
                cursor_factory=RealDictCursor
            )

            # verifica email existente
            cursor.execute(
                """
                SELECT * FROM usuarios
                WHERE email = %s
                """,
                [email]
            )

            usuario_existente = cursor.fetchone()

            if usuario_existente:

                conn.close()

                return render_template(
                    "cadastro.html",
                    erro="E-mail já cadastrado"
                )

            # criptografa senha
            senha_hash = generate_password_hash(
                senha
            )

            sql = """
                INSERT INTO usuarios
                (nome, email, senha, tipo)
                VALUES (%s, %s, %s, %s)
            """

            cursor.execute(
                sql,
                [nome, email, senha_hash, tipo]
            )

            conn.commit()

            conn.close()

            return redirect(
                url_for("listar_filmes")
            )

        return render_template(
            "cadastro.html",
            erro=None
        )

    except Exception as ex:

        print("erro:", str(ex))

        return jsonify({
            "message": str(ex)
        }), 500




@app.route("/logout")
def logout():
    session.pop('user', None)
    return redirect(url_for("login"))




if __name__ == '__main__':
    app.run(debug=True)