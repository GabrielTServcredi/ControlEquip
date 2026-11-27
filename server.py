import os
import secrets
import csv
import io
import threading
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from database import (
    atualizar_equipamento,
    buscar_equipamento_por_id,
    criar_equipamento,
    excluir_equipamento,
    filtrar_equipamentos,
    get_db,
    init_db,
    verificar_senha,
    contar_por_status,
    listar_logs,
    gerar_hash_senha
)

SESSOES = {}

class AlmoxarifadoHandler(BaseHTTPRequestHandler):
    def get_usuario_logado(self):
        cookie_header = self.headers.get("Cookie")
        if not cookie_header:
            return None
        cookies = SimpleCookie(cookie_header)
        if "session_id" in cookies:
            return SESSOES.get(cookies["session_id"].value)
        return None

    def redirecionar(self, destino, cookie_header=None):
        self.send_response(302)
        self.send_header("Location", destino)
        if cookie_header:
            self.send_header("Set-Cookie", cookie_header)
        self.end_headers()

    def enviar_html(self, html_str, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html_str.encode("utf-8"))

    def renderizar_gerenciador(self, user, titulo, action, eq=None, erro=""):
        with open("templates/gerenciador_equip.html", "r", encoding="utf-8") as f:
            html = f.read()

        dados = dict(eq) if eq else {}
        erro_html = f'<div class="erro">{erro}</div>' if erro else ""
        html = (html.replace("{{NOME_USUARIO}}", user["nome"])
                    .replace("{{PERFIL_USUARIO}}", user["perfil"])
                    .replace("{{TITULO}}", titulo)
                    .replace("{{ACTION}}", action)
                    .replace("{{MENSAGEM_ERRO}}", erro_html)
                    .replace("{{ID}}", str(dados.get("id", "")))
                    .replace("{{PATRIMONIO}}", dados.get("patrimonio", ""))
                    .replace("{{NOME}}", dados.get("nome", ""))
                    .replace("{{NUMERO_SERIE}}", dados.get("numero_serie", "") or "")
                    .replace("{{RESPONSAVEL}}", dados.get("responsavel", "") or "")
                    .replace("{{DATA_AQUISICAO}}", dados.get("data_aquisicao", "") or "")
                    .replace("{{OBSERVACOES}}", dados.get("observacoes", "") or ""))

        for cat in ["Notebook", "Monitor", "Periférico", "Ferramenta"]:
            html = html.replace(f"{{{{CAT_{cat}}}}}", "selected" if dados.get("categoria") == cat else "")
        for st in ["Disponível", "Em uso", "Em manutenção", "Baixado"]:
            html = html.replace(f"{{{{ST_{st}}}}}", "selected" if dados.get("status") == st else "")

        self.enviar_html(html)

    def do_GET(self):
        url_analisada = urlparse(self.path)
        caminho = url_analisada.path
        params = parse_qs(url_analisada.query)

        # 1. Arquivos Estáticos (CSS e Imagens em /static/img/...)
        if caminho.startswith("/static/"):
            arquivo_local = caminho.lstrip("/")
            if os.path.exists(arquivo_local) and os.path.isfile(arquivo_local):
                tipos = {
                    ".css": "text/css; charset=utf-8",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".svg": "image/svg+xml",
                    ".webp": "image/webp"
                }
                extensao = os.path.splitext(arquivo_local)[1].lower()
                content_type = tipos.get(extensao, "application/octet-stream")

                with open(arquivo_local, "rb") as f:
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.end_headers()
                    self.wfile.write(f.read())
            else:
                self.send_error(404)
            return

        # 2. Tela de Login
        if caminho == "/login":
            with open("templates/login.html", "r", encoding="utf-8") as f:
                html = f.read().replace("{{MENSAGEM_ERRO}}", "")
            self.enviar_html(html)
            return

        # 3. Tela de Cadastro
        if caminho == "/cadastro":
            with open("templates/cadastro.html", "r", encoding="utf-8") as f:
                html = f.read().replace("{{MENSAGEM_ERRO}}", "")
            self.enviar_html(html)
            return

        # 4. Logout
        if caminho == "/logout":
            cookie_header = self.headers.get("Cookie")
            if cookie_header:
                cookies = SimpleCookie(cookie_header)
                if "session_id" in cookies:
                    SESSOES.pop(cookies["session_id"].value, None)
            self.redirecionar("/login", "session_id=; Max-Age=0; Path=/")
            return

        # Verifica login
        user = self.get_usuario_logado()
        if not user:
            self.redirecionar("/login")
            return

        # 5. Dashboard (Listagem + Busca + Filtros)
        if caminho == "/":
            busca = params.get("busca", [""])[0].strip()
            categoria = params.get("categoria", [""])[0].strip()
            status = params.get("status", [""])[0].strip()

            equipamentos = filtrar_equipamentos(busca, categoria, status)

            linhas_html = ""
            for eq in equipamentos:
                acoes_td = ""
                if user["perfil"] == "ADMIN":
                    acoes_td = f"""
                    <td class="acoes">
                        <a href="/equipamentos/editar?id={eq['id']}" class="btn btn-sm">Editar</a>
                        <form method="POST" action="/equipamentos/excluir" style="display:inline;" onsubmit="return confirm('Excluir este equipamento?');">
                            <input type="hidden" name="id" value="{eq['id']}">
                            <button type="submit" class="btn btn-sm btn-danger">Excluir</button>
                        </form>
                    </td>
                    """
                badge_css = eq["status"].lower().replace(" ", "-").replace("í", "i").replace("ç", "c").replace("ã", "a")
                linhas_html += f"""
                <tr>
                    <td><strong>{eq['patrimonio']}</strong></td>
                    <td>
                        {eq['nome']}
                        {f'<br><small class="obs">{eq["observacoes"]}</small>' if eq['observacoes'] else ''}
                    </td>
                    <td>{eq['categoria']}</td>
                    <td>{eq['numero_serie'] or '-'}</td>
                    <td><span class="badge {badge_css}">{eq['status']}</span></td>
                    <td>{eq['responsavel'] or '-'}</td>
                    <td>{datetime.strptime(eq['data_aquisicao'], "%Y-%m-%d").strftime("%d/%m/%Y") or '-'}</td>
                    {acoes_td}
                </tr>
                """

            if not linhas_html:
                colspan = "8" if user["perfil"] == "ADMIN" else "7"
                linhas_html = f'<tr><td colspan="{colspan}" style="text-align:center; padding:20px;">Nenhum equipamento encontrado.</td></tr>'

            botoes_admin = '<div class="botoes-admin-container"><a href="/logs" class="btn">Mudanças recentes</a><a href="/equipamentos/novo" class="btn">+ Novo Equipamento</a></div>' if user["perfil"] == "ADMIN" else ""
            th_acoes = "<th>Ações</th>" if user["perfil"] == "ADMIN" else ""

            with open("templates/dashboard.html", "r", encoding="utf-8") as f:
                html = f.read()
                totais = contar_por_status()
                html = (html.replace("{{NOME_USUARIO}}", user["nome"])
                            .replace("{{PERFIL_USUARIO}}", user["perfil"])
                            .replace("{{BOTOES_ADMIN}}", botoes_admin)
                            .replace("{{TH_ACOES}}", th_acoes)
                            .replace("{{LINHAS_EQUIPAMENTOS}}", linhas_html)
                            .replace("{{BUSCA}}", busca)
                            .replace("{{CATEGORIA}}", categoria)
                            .replace("{{STATUS}}", status)
                            .replace("{{TOTAL_DISPONIVEL}}", str(totais["Disponível"]))
                            .replace("{{TOTAL_EM_USO}}", str(totais["Em uso"]))
                            .replace("{{TOTAL_MANUTENCAO}}", str(totais["Em manutenção"]))
                            .replace("{{TOTAL_BAIXADO}}", str(totais["Baixado"])))

                for cat in ["Notebook", "Monitor", "Periférico", "Ferramenta"]:
                    html = html.replace(f"{{{{FILTRO_CAT_{cat}}}}}", "selected" if categoria == cat else "")
                for st in ["Disponível", "Em uso", "Em manutenção", "Baixado"]:
                    html = html.replace(f"{{{{FILTRO_ST_{st}}}}}", "selected" if status == st else "")
                        

            self.enviar_html(html)
            return

        # 6. Formulário de Cadastro (ADMIN)
        if caminho == "/equipamentos/novo":
            if user["perfil"] != "ADMIN":
                self.enviar_html("<h1>403 Forbidden</h1><p>Acesso negado: perfil VIEWER não pode alterar dados.</p>", status=403)
                return
            self.renderizar_gerenciador(user, "Cadastrar Novo Equipamento", "/equipamentos/novo")
            return

        # 7. Formulário de Edição (ADMIN)
        if caminho == "/equipamentos/editar":
            if user["perfil"] != "ADMIN":
                self.enviar_html("<h1>403 Forbidden</h1><p>Acesso negado: perfil VIEWER não pode alterar dados.</p>", status=403)
                return
            eq_id = params.get("id", [""])[0]
            equipamento = buscar_equipamento_por_id(eq_id)
            if not equipamento:
                self.send_error(404)
                return
            self.renderizar_gerenciador(user, "Editar Equipamento", "/equipamentos/editar", equipamento)
            return
        #8. Exportar CSV
        if caminho == "/csv":
            busca = params.get("busca", [""])[0].strip()
            categoria = params.get("categoria", [""])[0].strip()
            status = params.get("status", [""])[0].strip()

            equipamentos = filtrar_equipamentos(busca, categoria, status)
            buffer = io.StringIO()
            escritor = csv.writer(buffer, delimiter=";")
            escritor.writerow(["Patrimônio", "Nome", "Categoria", "Número série", "Status", "Responsável", "Observações", "Data de aquisição", "Atualizado em"])
            for eq in equipamentos:
                escritor.writerow([eq["patrimonio"], eq["nome"], eq["categoria"], eq["numero_serie"], eq["status"], eq["responsavel"], eq["observacoes"], eq["data_aquisicao"], eq["atualizado_em"]])

            conteudo = buffer.getvalue().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8-sig")
            self.send_header("Content-Disposition", 'attachment; filename="dados.csv"')
            self.send_header("Content-Length", str(len(conteudo)))
            self.end_headers()
            
            # Envia o arquivo
            self.wfile.write(conteudo)
            return
        #9. Logs
        if caminho == "/logs":
            if user["perfil"] != "ADMIN":
                self.enviar_html("<h1>403 Forbidden</h1><p>Acesso negado: perfil VIEWER não pode alterar dados.</p>", status=403)
                return
            with open("templates/logs.html", "r", encoding="utf-8") as f:
                html = f.read()
                linhas_html = ""
                logs = listar_logs()
                for log in logs:
                    linhas_html += f"""
                    <tr>
                        <td><strong>{log['nome']}</strong></td>
                        <td>{log['campo_alterado']}</td>
                        <td>{log['atualizado_em']}</td>
                    </tr>
                    """
                html = (html.replace("{{NOME_USUARIO}}", user["nome"])
                            .replace("{{PERFIL_USUARIO}}", user["perfil"])
                            .replace("{{LINHAS_LOGS}}", linhas_html))
                self.enviar_html(html)
            return

        self.send_error(404, "Pagina nao encontrada")

    def do_POST(self):
        tamanho = int(self.headers.get("Content-Length", 0))
        corpo = self.rfile.read(tamanho).decode("utf-8")
        dados = parse_qs(corpo)

        # 1. Processar Login
        if self.path == "/login":
            email = dados.get("email", [""])[0].strip()
            senha = dados.get("senha", [""])[0]

            conn = get_db()
            user = conn.execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
            conn.close()

            if user and verificar_senha(senha, user["senha_hash"]):
                token = secrets.token_hex(16)
                SESSOES[token] = {"id": user["id"], "nome": user["nome"], "perfil": user["perfil"]}
                self.redirecionar("/", f"session_id={token}; HttpOnly; Path=/")
            else:
                with open("templates/login.html", "r", encoding="utf-8") as f:
                    erro_html = f'<div class="erro">E-mail ou senha inválidos.</div>'
                    html = f.read().replace("{{MENSAGEM_ERRO}}", erro_html)
                self.enviar_html(html, status=401)
                return
            # Proteção RBAC para rotas de escrita
            user = self.get_usuario_logado()
            if not user:
                self.redirecionar("/login")
                return
            if user["perfil"] != "ADMIN":
                self.enviar_html("403 ForbiddenAcesso negado: perfil VIEWER não pode alterar dados.", status=403)
                return
        # 2. Cadastrar usuário
        if self.path == "/cadastro":
            user_name = dados.get("user", [""])[0].strip() 
            email = dados.get("email", [""])[0].strip()
            senha = dados.get("senha", [""])[0]
            senha_confirm = dados.get("senha_confirm", [""])[0]
            if senha != senha_confirm:
                with open("templates/cadastro.html", "r", encoding="utf-8") as f:
                    erro_html = f'<div class="erro">Senhas não são as mesmas nos dois campos.</div>'
                    html = f.read().replace("{{MENSAGEM_ERRO}}", erro_html)
                self.enviar_html(html, status=401)
                return
            conn = get_db()
            user = conn.execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
            conn.close()
            if not user:
                senha_segura = gerar_hash_senha(senha)
                conn = get_db()
                conn.execute(
                    "INSERT INTO usuarios (nome, email, senha_hash, perfil) VALUES (?, ?, ?, ?)",
                    (user_name, email, senha_segura, "VIEWER")
                )
                conn.commit()
                self.redirecionar("/")
            else:
                with open("templates/cadastro.html", "r", encoding="utf-8") as f:
                    
                    erro_html = '<div class="erro">E-mail já cadastrado.</div>'
                    html = f.read().replace("{{MENSAGEM_ERRO}}", erro_html)
                self.enviar_html(html, status=401)
                return
            # Proteção RBAC para rotas de escrita
            user = self.get_usuario_logado()
            if not user:
                self.redirecionar("/login")
                return
            if user["perfil"] != "ADMIN":
                self.enviar_html("403 ForbiddenAcesso negado: perfil VIEWER não pode alterar dados.", status=403)
                return
        # 3. Cadastrar Equipamento
        if self.path == "/equipamentos/novo":
            patrimonio = dados.get("patrimonio", [""])[0].strip()
            nome = dados.get("nome", [""])[0].strip()
            categoria = dados.get("categoria", [""])[0].strip()
            numero_serie = dados.get("numero_serie", [""])[0].strip()
            status = dados.get("status", ["Disponível"])[0].strip()
            responsavel = dados.get("responsavel", [""])[0].strip()
            data_aquisicao = dados.get("data_aquisicao", [""])[0].strip()
            observacoes = dados.get("observacoes", [""])[0].strip()
            user = self.get_usuario_logado()
            if not user:
                self.redirecionar("/login")
            user_id = user["id"]
            if not patrimonio or not nome or not categoria or not status:
                self.renderizar_gerenciador(
                    user,
                    "Cadastrar Novo Equipamento",
                    "/equipamentos/novo",
                    erro="Preencha todos os campos obrigatórios (*).",
                )
                return
            sucesso, erro_msg = criar_equipamento(
                patrimonio,
                nome,
                categoria,
                numero_serie,
                status,
                responsavel,
                data_aquisicao,
                observacoes,
                user_id,
            )
            if sucesso:
                self.redirecionar("/")
            else:
                form_dados = {
                    "patrimonio": patrimonio,
                    "nome": nome,
                    "categoria": categoria,
                    "numero_serie": numero_serie,
                    "status": status,
                    "responsavel": responsavel,
                    "data_aquisicao": data_aquisicao,
                    "observacoes": observacoes,
                    "user_id": user_id,
                }
                self.renderizar_gerenciador(
                    user,
                    "Cadastrar Novo Equipamento",
                    "/equipamentos/novo",
                    form_dados,
                    erro_msg,
                )
            return
        # 4. Editar Equipamento
        if self.path == "/equipamentos/editar":
            eq_id = dados.get("id", [""])[0]
            patrimonio = dados.get("patrimonio", [""])[0].strip()
            nome = dados.get("nome", [""])[0].strip()
            categoria = dados.get("categoria", [""])[0].strip()
            numero_serie = dados.get("numero_serie", [""])[0].strip()
            status = dados.get("status", [""])[0].strip()
            responsavel = dados.get("responsavel", [""])[0].strip()
            data_aquisicao = dados.get("data_aquisicao", [""])[0].strip()
            observacoes = dados.get("observacoes", [""])[0].strip()
            user = self.get_usuario_logado()
            if not user:
                self.redirecionar("/login")
            user_id = user["id"]
            sucesso, erro_msg = atualizar_equipamento(
                eq_id,
                patrimonio,
                nome,
                categoria,
                numero_serie,
                status,
                responsavel,
                data_aquisicao,
                observacoes,
                user_id,
            )
            if sucesso:
                self.redirecionar("/")
            else:
                form_dados = {
                    "id": eq_id,
                    "patrimonio": patrimonio,
                    "nome": nome,
                    "categoria": categoria,
                    "numero_serie": numero_serie,
                    "status": status,
                    "responsavel": responsavel,
                    "data_aquisicao": data_aquisicao,
                    "observacoes": observacoes,
                    "user_id": user_id,
                }
                self.renderizar_gerenciador(
                    user,
                    "Editar Equipamento",
                    "/equipamentos/editar",
                    form_dados,
                    erro_msg,
                )
            return
        # 5. Excluir Equipamento
        if self.path == "/equipamentos/excluir":
            eq_id = dados.get("id", [""])[0]
            user = self.get_usuario_logado()
            if not user:
                self.redirecionar("/login")
            user_id = user["id"]
            excluir_equipamento(user_id,eq_id)
            self.redirecionar("/")
            return
        self.send_error(404)


if __name__ == "__main__":
    init_db()
    servidor = HTTPServer(("localhost", 8000), AlmoxarifadoHandler)
    print("Servidor rodando em http://localhost:8000/login")
    servidor.serve_forever()   