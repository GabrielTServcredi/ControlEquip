import sqlite3
import hashlib
import os

DB_NAME = "almoxarifado.db"

def gerar_hash_senha(senha: str) -> str:
    #Gera um hash seguro usando PBKDF2 com salt aleatório.
    salt = os.urandom(16)
    chave = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}:{chave.hex()}"

def verificar_senha(senha_digitada: str, hash_salvo: str) -> bool:
    #Compara a senha digitada com o hash salvo no banco.
    salt_hex, chave_hex = hash_salvo.split(":")
    salt = bytes.fromhex(salt_hex)
    nova_chave = hashlib.pbkdf2_hmac("sha256", senha_digitada.encode("utf-8"), salt, 100_000)
    return nova_chave.hex() == chave_hex

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row  # Permite acessar colunas pelo nome
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Tabela de Usuários
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome VARCHAR(255) NOT NULL,
            email VARCHAR(255) UNIQUE NOT NULL,
            senha_hash VARCHAR(200) NOT NULL,
            perfil VARCHAR(6) NOT NULL,
            criado_em TIMESTAMP DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # Tabela de Equipamentos
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS equipamentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio VARCHAR(255) UNIQUE NOT NULL,
            nome VARCHAR(255) NOT NULL,
            categoria VARCHAR(100) NOT NULL,
            numero_serie VARCHAR(100),
            status VARCHAR(13) NOT NULL,
            responsavel VARCHAR(255),
            observacoes VARCHAR(255),
            data_aquisicao DATE,
            atualizado_em TIMESTAMP DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # Tabela de Movimentacao
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS logs_movimentacao (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_usuario INTEGER NOT NULL,
            campo_alterado VARCHAR(100) NOT NULL,
            atualizado_em TIMESTAMP DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # Seed: Cria o ADMIN padrão se não existir
    cursor.execute("SELECT id FROM usuarios WHERE email = ?", ("admin@empresa.com",))
    if not cursor.fetchone():
        senha_segura = gerar_hash_senha("admin123")
        cursor.execute(
            "INSERT INTO usuarios (nome, email, senha_hash, perfil) VALUES (?, ?, ?, ?)",
            ("Administrador", "admin@empresa.com", senha_segura, "ADMIN")
        )
        print("Seed executado: Usuário admin@empresa.com criado com sucesso.")
    # Seed: Cria o VIEWER padrão se não existir
    cursor.execute("SELECT id FROM usuarios WHERE email = ?", ("viewer@empresa.com",))
    if not cursor.fetchone():
        senha_viewer = gerar_hash_senha("viewer123")
        cursor.execute(
            "INSERT INTO usuarios (nome, email, senha_hash, perfil) VALUES (?, ?, ?, ?)",
            ("Visitante", "viewer@empresa.com", senha_viewer, "VIEWER")
        )
        print("Seed executado: Usuário viewer@empresa.com criado.")
    conn.commit()

def listar_equipamentos():
    conn = get_db()
    itens = conn.execute(
        """SELECT 
            *
         FROM equipamentos ORDER BY id DESC"""
    ).fetchall()
    return itens
    conn.close()

def listar_logs():
    conn = get_db()
    logs = conn.execute(
        """SELECT 
                u.nome,
                logs.campo_alterado,
                strftime('%d/%m/%Y %H:%M:%S', logs.atualizado_em) as atualizado_em
            FROM logs_movimentacao logs 
            LEFT JOIN usuarios u on u.id = logs.id_usuario 
            ORDER BY logs.atualizado_em DESC"""
    ).fetchall()
    return logs
    conn.close()

def buscar_equipamento_por_id(equip_id):
    conn = get_db()
    item = conn.execute(
        """SELECT 
                *
            FROM equipamentos WHERE id = ?""", (equip_id,)
    ).fetchone()
    return item
    conn.close()

def criar_equipamento(
    patrimonio,
    nome,
    categoria,
    numero_serie,
    status,
    responsavel,
    data_aquisicao,
    observacoes,
    user_id,
):
    conn = get_db()
    try:
        cursor = conn.execute(
            """
            INSERT INTO equipamentos 
            (patrimonio, nome, categoria, numero_serie, status, responsavel, data_aquisicao, observacoes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                patrimonio,
                nome,
                categoria,
                numero_serie,
                status,
                responsavel,
                data_aquisicao,
                observacoes,
            ),
        )
        novo_eq_id = cursor.lastrowid
        conn.commit()
        atualizar_novo_log_movimentacao(user_id, novo_eq_id)
        return True, None
    except sqlite3.IntegrityError as e:
        if "equipamentos.patrimonio" in str(e):
            return False, f"O código do patrimônio já está cadastrado."
        else:
            return False, f"Erro de validação nos dados: {str(e)}"
    except sqlite3.Error as e:
        return False, f"Erro no banco de dados ao atualizar equipamento: {str(e)}"
    finally:
        conn.close()

def atualizar_equipamento(
    equip_id,
    patrimonio,
    nome,
    categoria,
    numero_serie,
    status,
    responsavel,
    data_aquisicao,
    observacoes,
    user_id
):
    conn = get_db()
    try:
        item_original = buscar_equipamento_por_id(equip_id)
        conn.execute(
            """
            UPDATE equipamentos 
            SET patrimonio = ?, nome = ?, categoria = ?, numero_serie = ?, 
                status = ?, responsavel = ?, data_aquisicao = ?, observacoes = ?,
                atualizado_em = CURRENT_TIMESTAMP
            WHERE id = ?
        """,
            (
                patrimonio,
                nome,
                categoria,
                numero_serie,
                status,
                responsavel,
                data_aquisicao,
                observacoes,
                equip_id,
            ),
        )
        conn.commit()
        atualizar_log_movimentacao(user_id, item_original, equip_id, patrimonio, nome, categoria, numero_serie, status, responsavel, data_aquisicao, observacoes)
        return True, None
    except sqlite3.IntegrityError as e:
        if "equipamentos.patrimonio" in str(e):
            return False, f"O código do patrimônio já está cadastrado."
        else:
            return False, f"Erro de validação nos dados: {str(e)}"
    except sqlite3.Error as e:
        return False, f"Erro no banco de dados ao atualizar equipamento: {str(e)}"
    finally:
        conn.close()

def atualizar_log_movimentacao(
    user_id,
    item_original,
    equip_id,
    patrimonio,
    nome,
    categoria,
    numero_serie,
    status,
    responsavel,
    data_aquisicao,
    observacoes):
    alteracoes = ""
    if item_original["patrimonio"] != patrimonio:
        alteracoes += '/ patrimônio para "' + patrimonio + '" '
    if item_original["nome"] != nome:
        alteracoes += '/ nome para "' + nome + '" '
    if item_original["categoria"] != categoria:
        alteracoes += '/ categoria para "' + categoria + '" '
    if item_original["numero_serie"] != numero_serie:
        alteracoes += '/ numero série para "' + numero_serie + '" '
    if item_original["status"] != status:
        alteracoes += '/ status para "' + status + '"'
    if item_original["responsavel"] != responsavel:
        alteracoes += '/ responsável para "' + responsavel + '" '
    if item_original["data_aquisicao"] != data_aquisicao:
        alteracoes += '/ data de aquisição para "' + data_aquisicao + '" '
    if item_original["observacoes"] != observacoes:
        alteracoes += '/ observações para "' + observacoes + '" '
    
    if alteracoes != "":
        alteracoes = "Alterou o(a)" + alteracoes[1:]
        conn = get_db()
        conn.execute("""INSERT INTO logs_movimentacao (id_usuario, campo_alterado) VALUES (?, ?)""", (user_id, alteracoes,),)
        conn.commit()
        conn.close()
        
def atualizar_novo_log_movimentacao(user_id,equip_id,delete = False):
    conn = get_db()
    equip_nome = conn.execute("""SELECT nome FROM EQUIPAMENTOS WHERE id = ?""", (equip_id,),).fetchone()
    if delete:
        alteracoes = 'Excluiu o equipamento "' + equip_nome[0] + '"'
    else:
        alteracoes = 'Adicionou o equipamento "' + equip_nome[0] + '"'
    conn.execute("""INSERT INTO logs_movimentacao (id_usuario, campo_alterado) VALUES (?, ?)""", (user_id, alteracoes,),)
    conn.commit()
    conn.close()

def excluir_equipamento(user_id,equip_id):
    conn = get_db()
    atualizar_novo_log_movimentacao(user_id,equip_id,True)
    conn.execute('DELETE FROM equipamentos WHERE id = ?', (equip_id,))
    conn.commit()
    conn.close()

def filtrar_equipamentos(busca="", categoria="", status=""):
    conn = get_db()
    query = """SELECT 
                *
            FROM equipamentos WHERE 1=1"""
    params = []
    if busca:
        query += " AND (nome LIKE ? OR patrimonio LIKE ?)"
        params.extend([f"%{busca}%", f"%{busca}%"])
    if categoria:
        query += " AND categoria = ?"
        params.append(categoria)
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY id DESC"
    itens = conn.execute(query, params).fetchall()
    return itens
    conn.close()

def contar_por_status():
    conn = get_db()
    rows = conn.execute(
        "SELECT status, COUNT(*) as total FROM equipamentos GROUP BY status"
    ).fetchall()

    # Inicia zerado para não quebrar se não houver itens de algum status
    contagem = {
        "Disponível": 0,
        "Em uso": 0,
        "Em manutenção": 0,
        "Baixado": 0,
    }
    for row in rows:
        if row["status"] in contagem:
            contagem[row["status"]] = row["total"]
    return contagem