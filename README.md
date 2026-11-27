# ControlEquip - Sistema de Controle de Almoxarifado

Aplicação web desenvolvida em Python puro (`http.server` + `sqlite3`) para gerenciamento de inventário de equipamentos com controle de acesso baseado em perfis (`ADMIN` e `VIEWER`).

## Como Executar
1. Certifique-se de ter o **Python 3.8+** instalado (não requer instalação de pacotes externos).
2. No terminal, acesse a pasta do projeto e execute:
   ```bash
   python server.py
   ```
3. Abra o navegador em: `http://localhost:8000/login`

## Credenciais Iniciais (Seed)
- **ADMIN:** `admin@empresa.com` | Senha: `admin123` (Acesso total)
- **VIEWER:** `viewer@empresa.com` | Senha: `viewer123` (Somente visualização e filtros)
