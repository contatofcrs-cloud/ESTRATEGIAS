# ===============================================================================
# 🏆 BOT DE ESTATÍSTICAS DE CONFRONTO V2.5.2 - AJUSTADO PARA RAILWAY
# - Lógica de Veredito: Aprovação Estrita (100% de 6 Critérios)
# - Credenciais e API Keys lidas de Variáveis de Ambiente (Railway).
# ===============================================================================

# 🛠️ PASSO 1: INSTALAÇÃO (Removida a chamada !pip install, será feita pelo Railway)

# ===== Importações Essenciais =====
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import requests
from datetime import datetime, timedelta
import nest_asyncio
import asyncio
import logging
import os # NOVO: Para ler variáveis de ambiente
import json # NOVO: Para manipular o JSON das credenciais
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes
from telegram.error import BadRequest
from gspread.exceptions import WorksheetNotFound 

# Configuração de Logging 
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
# Aplicar nest_asyncio para ambientes de notebook (Mantido, mas irrelevante no Railway)
try:
    nest_asyncio.apply()
except RuntimeError:
    pass

# ===== Variáveis de Configuração (LIDANDO COM VARIÁVEIS DE AMBIENTE DO RAILWAY) =====
# IMPORTANTE: Os nomes das variáveis DEVEM corresponder aos nomes no seu Railway
BOT_TOKEN = os.environ.get("BOT_TOKEN") 
API_KEY = os.environ.get("API_KEY") 
GSHEETS_CREDS_JSON = os.environ.get("GSPREAD_CREDS_JSON") # Conteúdo JSON das credenciais
# Mantida a URL, mas idealmente seria lida de uma variável de ambiente também
SHEET_URL = "https://docs.google.com/spreadsheets/d/1Ro1Fr8UsKvi-uTw2Qw3WLD0SrnRFQXrh2oEvd_avpLw/edit?usp=drivesdk" 

# Nome temporário do arquivo JSON para autenticação local
SPREADSHEET_FILE = "service_account.json" 

# Mapeamento de Ligas
LIGAS_MAP = {
    "CL": {"sheet_past": "CL", "sheet_future": "CL_FJ"}, 
    "BSA": {"sheet_past": "BSA", "sheet_future": "BSA_FJ"}, 
    "BL1": {"sheet_past": "BL1", "sheet_future": "BL1_FJ"},
    "PL": {"sheet_past": "PL", "sheet_future": "PL_FJ"}, 
    "ELC": {"sheet_past": "ELC", "sheet_future": "ELC_FJ"},
    "DED": {"sheet_past": "DED", "sheet_future": "DED_FJ"}, 
    "PD": {"sheet_past": "PD", "sheet_future": "PD_FJ"}, 
    "PPL": {"sheet_past": "PPL", "sheet_future": "PPL_FJ"}, 
    "SA": {"sheet_past": "SA", "sheet_future": "SA_FJ"}, 
    "FL1": {"sheet_past": "FL1", "sheet_future": "FL1_FJ"},
}
ABAS_PASSADO = list(LIGAS_MAP.keys()) 

ULTIMOS = 10 
SHEET_CACHE = {}
CACHE_DURATION_SECONDS = 3600 
MAX_GAMES_LISTED = 30 

# ===== Conectar planilha (BLOCO AJUSTADO PARA LER CREDENCIAIS DO RAILWAY) =====
client = None
try:
    if not GSHEETS_CREDS_JSON:
        # Se a variável de ambiente estiver vazia, tentar baixar o arquivo.
        # ISSO É UM FALLBACK, NÃO RECOMENDADO NO RAILWAY.
        logging.warning("GSHEETS_CREDS_JSON não definida. Tentando método antigo (gdown)...")
        import gdown
        gdown.download("https://drive.google.com/uc?id=13276XQueiiu4ML8W3643MFCbGKg7ktEV", SPREADSHEET_FILE, quiet=True) 
        
        # Continuar com a autenticação normal
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = ServiceAccountCredentials.from_json_keyfile_name(SPREADSHEET_FILE, scope)
        client = gspread.authorize(creds)

    else:
        # Método principal para Railway: Carregar JSON da variável de ambiente
        creds_info = json.loads(GSHEETS_CREDS_JSON)
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_info, scope)
        client = gspread.authorize(creds)

    logging.info("✅ Conexão GSheets estabelecida.")
except Exception as e:
    logging.error(f"❌ ERRO DE AUTORIZAÇÃO GSHEET (Verifique GSPREAD_CREDS_JSON): {e}")


# Se a conexão falhar, o cliente pode ser None, resultando em erros posteriores.
if client is None:
    logging.critical("❌ O BOT NÃO PODE INICIAR: Falha na conexão GSheets. Verifique variáveis de ambiente.")
#else:
    # Remove o arquivo temporário após a autenticação (opcional)
    # if os.path.exists(SPREADSHEET_FILE):
    #     os.remove(SPREADSHEET_FILE)

# =================================================================================
# O restante do código permanece o mesmo.
# =================================================================================


# 💾 FUNÇÕES DE SUPORTE E CACHING 
# ... [O CÓDIGO AQUI É O MESMO QUE O ANTERIOR] ...
def safe_int(v):
    try: return int(v)
    except: return 0

def get_sheet_data(aba_code):
    """Obtém dados da aba de histórico (sheet_past)."""
    global SHEET_CACHE
    agora = datetime.now()
    
    # ❌ VERIFICAÇÃO CRÍTICA
    if client is None:
        logging.error("Cliente GSheets não está autenticado.")
        return []
        
    aba_name = LIGAS_MAP[aba_code]['sheet_past']

    if aba_name in SHEET_CACHE:
        cache_tempo = SHEET_CACHE[aba_name]['timestamp']
        if (agora - cache_tempo).total_seconds() < CACHE_DURATION_SECONDS:
            return SHEET_CACHE[aba_name]['data']

    try:
        sh = client.open_by_url(SHEET_URL)
        linhas = sh.worksheet(aba_name).get_all_records() 
    except Exception as e:
        if aba_name in SHEET_CACHE: return SHEET_CACHE[aba_name]['data']
        raise e 
        
    SHEET_CACHE[aba_name] = { 'data': linhas, 'timestamp': agora }
    return linhas

def get_sheet_data_future(aba_code):
    """Obtém dados da aba de cache de jogos futuros (sheet_future)."""
    
    if client is None:
        logging.error("Cliente GSheets não está autenticado.")
        return []
        
    aba_name = LIGAS_MAP[aba_code]['sheet_future']

    try:
        sh = client.open_by_url(SHEET_URL)
        linhas_raw = sh.worksheet(aba_name).get_all_values() 
    except WorksheetNotFound: 
        logging.warning(f"Aba de futuros jogos '{aba_name}' não encontrada. Retornando lista vazia.")
        return []
    except Exception as e:
        logging.error(f"Erro ao buscar cache de futuros jogos em {aba_name}: {e}")
        return []

    if not linhas_raw or len(linhas_raw) <= 1: 
        return []

    data_rows = linhas_raw[1:] 
    
    jogos = []
    for row in data_rows:
        if len(row) >= 4:
            jogos.append({
                "Mandante_Nome": row[0],
                "Visitante_Nome": row[1],
                "Data_Hora": row[2],
                "Matchday": safe_int(row[3])
            })
    
    return jogos

async def pre_carregar_cache_sheets():
    # ❌ VERIFICAÇÃO CRÍTICA
    if client is None:
        logging.warning("Não foi possível pré-carregar caches: Cliente GSheets indisponível.")
        return
        
    for aba in ABAS_PASSADO:
        try:
            get_sheet_data(aba)
            logging.info(f"Cache de histórico para {aba} pré-carregado.")
        except Exception as e:
            logging.warning(f"Não foi possível pré-carregar cache para {aba}: {e}")
        await asyncio.sleep(1)

# =================================================================================
# 🎯 FUNÇÕES DE API E ATUALIZAÇÃO 
# ... [O CÓDIGO AQUI É O MESMO QUE O ANTERIOR] ...
def buscar_jogos(league_code, status_filter):
    # Implementação da busca de jogos na API
    try:
        # ❌ VERIFICAÇÃO CRÍTICA
        if not API_KEY:
             logging.error("Chave API_KEY não definida. Abortando busca de jogos.")
             return []
             
        url = f"https://api.football-data.org/v4/competitions/{league_code}/matches?status={status_filter}"
        
        # Ajusta a URL para buscar todos agendados
        if status_filter == "ALL": 
             url = f"https://api.football-data.org/v4/competitions/{league_code}/matches"
        # Mantém o filtro para IN_PLAY (AO VIVO)
        if status_filter == "IN_PLAY": 
             url = f"https://api.football-data.org/v4/competitions/{league_code}/matches?status=IN_PLAY"


        r = requests.get(
            url,
            headers={"X-Auth-Token": API_KEY}, timeout=10
        )
        r.raise_for_status()
    except Exception as e:
        logging.error(f"Erro ao buscar jogos {status_filter} para {league_code}: {e}")
        return []
    
    all_matches = r.json().get("matches", [])
    
    # Retorna jogos agendados
    if status_filter == "ALL":
        return [m for m in all_matches if m.get('status') in ['SCHEDULED', 'TIMED']]
    
    # Retorna jogos ao vivo (LIVE)
    elif status_filter == "IN_PLAY":
        jogos_live = []
        for m in all_matches:
            if m.get('status') == "IN_PLAY":
                try:
                    score = m.get("score", {})
                    current_score = score.get("regularTime", {}) or score.get("fullTime", {})
                    
                    gm = current_score.get("home") if current_score.get("home") is not None else 0
                    gv = current_score.get("away") if current_score.get("away") is not None else 0

                    jogos_live.append({
                        "Mandante_Nome": m.get("homeTeam", {}).get("name", ""),
                        "Visitante_Nome": m.get("awayTeam", {}).get("name", ""),
                        "Status": m.get('status'),
                        "Score_M": gm,
                        "Score_V": gv
                    })
                except Exception as e:
                    logging.error(f"Erro ao processar jogo IN_PLAY: {e}")
                    continue
        return jogos_live
    
    # Retorna jogos finalizados para histórico
    else:
        jogos = []
        for m in all_matches:
            if m.get('status') == "FINISHED":
                try:
                    jogo_data = datetime.strptime(m['utcDate'][:10], "%Y-%m-%d")
                    ft = m.get("score", {}).get("fullTime", {})
                    ht = m.get("score", {}).get("halfTime", {})
                    if ft.get("home") is None: continue
                    
                    gm, gv = ft.get("home",0), ft.get("away",0)
                    
                    ht = m.get("score", {}).get("halfTime", {})
                    gm1, gv1 = ht.get("home",0), ht.get("away",0)


                    jogos.append({
                        "Mandante": m.get("homeTeam", {}).get("name", ""),
                        "Visitante": m.get("awayTeam", {}).get("name", ""),
                        "Gols Mandante": gm, "Gols Visitante": gv,
                        "Gols Mandante 1T": gm1, "Gols Visitante 1T": gv1,
                        "Gols Mandante 2T": gm - gm1, "Gols Visitante 2T": gv - gv1,
                        "Data": jogo_data.strftime("%d/%m/%Y")
                    })
                except: continue
        return sorted(jogos, key=lambda x: datetime.strptime(x['Data'], "%d/%m/%Y"))

async def atualizar_planilhas():
    # Implementação da atualização de planilhas
    global SHEET_CACHE
    
    # ❌ VERIFICAÇÃO CRÍTICA
    if client is None:
        logging.error("Cliente GSheets não está autenticado. Abortando atualização.")
        return

    try: sh = client.open_by_url(SHEET_URL)
    except Exception as e: 
        logging.error(f"Erro ao abrir planilha para atualização: {e}.")
        return

    for aba_code, aba_config in LIGAS_MAP.items():
        # 1. ATUALIZAÇÃO DO HISTÓRICO (ABA_PASSADO)
        aba_past = aba_config['sheet_past']
        try: ws_past = sh.worksheet(aba_past)
        except: continue

        jogos_finished = buscar_jogos(aba_code, "FINISHED")
        await asyncio.sleep(10) 
        
        if jogos_finished:
            try:
                exist = ws_past.get_all_records()
                keys_exist = {(r['Mandante'], r['Visitante'], r['Data']) for r in exist}
                novas_linhas = []
                for j in jogos_finished:
                    key = (j["Mandante"], j["Visitante"], j["Data"])
                    if key not in keys_exist:
                        novas_linhas.append([
                            j["Mandante"], j["Visitante"], j["Gols Mandante"], j["Gols Visitante"],
                            j["Gols Mandante 1T"], j["Gols Visitante 1T"],
                            j["Gols Mandante 2T"], j["Gols Visitante 2T"], j["Data"]
                        ])
                
                if novas_linhas:
                    ws_past.append_rows(novas_linhas)
                    logging.info(f"✅ {len(novas_linhas)} jogos adicionados ao histórico de {aba_past}.")
                
                if aba_past in SHEET_CACHE: del SHEET_CACHE[aba_past]

            except Exception as e:
                logging.error(f"Erro ao inserir dados na planilha {aba_past}: {e}")

        # 2. ATUALIZAÇÃO DO CACHE DE FUTUROS JOGOS (ABA_FUTURE)
        aba_future = aba_config['sheet_future']
        ws_future = None
        
        try:
            ws_future = sh.worksheet(aba_future)
        except WorksheetNotFound:
            try:
                logging.warning(f"Aba de futuros jogos '{aba_future}' não encontrada. Criando...")
                ws_future = sh.add_worksheet(title=aba_future, rows=100, cols=10)
            except Exception as e_create:
                logging.error(f"❌ ERRO fatal ao tentar criar a aba '{aba_future}': {e_create}")
                continue 
        except Exception as e:
            logging.error(f"Erro desconhecido ao acessar aba '{aba_future}': {e}")
            continue

        if not ws_future:
            continue
        
        jogos_future = buscar_jogos(aba_code, "ALL") 
        await asyncio.sleep(10)
        
        try:
            ws_future.clear() 
            ws_future.update('A1:D1', [['Mandante', 'Visitante', 'Data/Hora', 'Matchday']])
            
            if jogos_future:
                linhas_future = []
                for m in jogos_future:
                    matchday = m.get("matchday", "")
                    utc_date = m.get('utcDate', '')
                    if utc_date:
                        try:
                            data_utc = datetime.strptime(utc_date[:16], '%Y-%m-%dT%H:%M')
                            if data_utc < datetime.now() + timedelta(days=90):
                                linhas_future.append([
                                    m.get("homeTeam", {}).get("name"), 
                                    m.get("awayTeam", {}).get("name"), 
                                    utc_date, 
                                    matchday
                                ])
                        except:
                            continue

                if linhas_future:
                    ws_future.append_rows(linhas_future, value_input_option='USER_ENTERED')
                    logging.info(f"✅ {len(linhas_future)} jogos futuros atualizados no cache de {aba_future}.")
                else:
                    logging.info(f"⚠️ Nenhuma partida agendada para {aba_code}. Cache {aba_future} limpo.")
                
        except Exception as e:
            logging.error(f"Erro ao atualizar cache de futuros jogos em {aba_future}: {e}")
        
        await asyncio.sleep(3) 


async def atualizar_periodicamente(intervalo=3600):
    while True:
        await atualizar_planilhas()
        logging.info(f"Próxima atualização em {intervalo/60} minutos...")
        await asyncio.sleep(intervalo)

# =================================================================================
# 📈 FUNÇÕES DE CÁLCULO E FOCADAS EM GAT (COM OS 6 CRITÉTERRIOS)
# ... [O CÓDIGO AQUI É O MESMO QUE O ANTERIOR] ...
# Constantes do Filtro Estrito (6 CRITÉRIOS)
GAT_MIN = 60.0
BTTS_MIN = 60.0
GP_MIN = 1.50
GC_MIN = 1.00
TOT1T_MIN = 1.00
TOT2T_MIN = 1.00

def safe_int(v):
    try: return int(v)
    except: return 0

def get_pct_float(acertos, total_jogos):
    """Calcula a porcentagem de um evento."""
    try: return (acertos / total_jogos) * 100.0
    except: return 0.0

def calcular_estatisticas_time(time, aba, ultimos=None, casa_fora=None):
    """
    Calcula as 6 métricas essenciais para o Filtro Estrito: GAT, BTTS, GP/GC,
    e Média Total de Gols por Tempo (1T/2T).
    """
    d = {"time":time,"jogos_time":0,"jogos_casa":0,"jogos_fora":0,
         # CÁLCULOS ESSENCIAIS PARA O FILTRO ESTRITO
         "GAT_casa": 0, "GAT_fora": 0, "BTTS_casa": 0, "BTTS_fora": 0,
         "gols_marcados_casa": 0, "gols_sofridos_casa": 0,
         "gols_marcados_fora": 0, "gols_sofridos_fora": 0,
         "gols_total_1t_casa": 0, "gols_total_2t_casa": 0,
         "gols_total_1t_fora": 0, "gols_total_2t_fora": 0
         }

    try: linhas = get_sheet_data(aba) 
    except: return {"time":time, "jogos_time": 0}

    # ... [Filtragem por Casa/Fora e Últimos Jogos] ...
    if casa_fora=="casa":
        linhas = [l for l in linhas if l['Mandante']==time]
    elif casa_fora=="fora":
        linhas = [l for l in linhas if l['Visitante']==time]
    else:
        linhas = [l for l in linhas if l['Mandante']==time or l['Visitante']==time]

    try: linhas.sort(key=lambda x: datetime.strptime(x['Data'], "%d/%m/%Y"), reverse=False)
    except: pass
    
    if ultimos: 
        linhas = linhas[-ultimos:]

    for linha in linhas:
        em_casa = (time == linha['Mandante'])
        gm, gv = safe_int(linha['Gols Mandante']), safe_int(linha['Gols Visitante'])
        gm1, gv1 = safe_int(linha['Gols Mandante 1T']), safe_int(linha['Gols Visitante 1T'])
        gm2, gv2 = gm-gm1, gv-gv1
        
        # Totais de Gols por Tempo
        total1, total2 = gm1+gv1, gm2+gv2
        d["jogos_time"] += 1

        if em_casa: 
            d["jogos_casa"] += 1
            d["gols_marcados_casa"] += gm 
            d["gols_sofridos_casa"] += gv 
            d["gols_total_1t_casa"] += total1
            d["gols_total_2t_casa"] += total2
            
            # CÁLCULO DE FREQUÊNCIAS
            if total1 > 0 and total2 > 0: d["GAT_casa"] += 1
            if gm > 0 and gv > 0: d["BTTS_casa"] += 1

        else: 
            d["jogos_fora"] += 1
            d["gols_marcados_fora"] += gv 
            d["gols_sofridos_fora"] += gm 
            d["gols_total_1t_fora"] += total1
            d["gols_total_2t_fora"] += total2

            # CÁLCULO DE FREQUÊNCIAS
            if total1 > 0 and total2 > 0: d["GAT_fora"] += 1
            if gm > 0 and gv > 0: d["BTTS_fora"] += 1

    return d


def analisar_confronto_estrito(d_m, d_v):
    """
    Implementa a Lógica Binária: 100% de aprovação nos 6 critérios ou REJEIÇÃO.
    """
    
    # 0. Coleta de Dados e Médias
    jm, jv = d_m.get('jogos_casa', 0), d_v.get('jogos_fora', 0)
    
    if jm < 3 or jv < 3: # Mínimo de 3 jogos para uma análise básica
        return {'status': '❌ **REJEITADO (Dados Insuficientes)**', 
                'detalhes': f'Mínimo de 3 jogos não atingido. (M: {jm} | V: {jv})',
                'aprovado': False,
                'prob_media_ponderada': 0.0,
                'odd_justa': 999.0
        }

    def calcular_criterios(dado, jogos, tipo='casa'):
        # Médias e Frequências de uma equipe (Mandante ou Visitante)
        
        gp_gols = dado.get(f'gols_marcados_{tipo}', 0)
        gc_gols = dado.get(f'gols_sofridos_{tipo}', 0)
        tot1t_gols = dado.get(f'gols_total_1t_{tipo}', 0)
        tot2t_gols = dado.get(f'gols_total_2t_{tipo}', 0)

        gp = gp_gols / jogos
        gc = gc_gols / jogos
        tot1t = tot1t_gols / jogos
        tot2t = tot2t_gols / jogos
        
        gat_pct = get_pct_float(dado.get(f'GAT_{tipo}', 0), jogos)
        btts_pct = get_pct_float(dado.get(f'BTTS_{tipo}', 0), jogos)

        # Checagem dos 6 critérios
        checks = {
            'GAT': gat_pct >= GAT_MIN,
            'BTTS': btts_pct >= BTTS_MIN,
            'GP': gp >= GP_MIN,
            'GC': gc >= GC_MIN,
            'TOT1T': tot1t >= TOT1T_MIN,
            'TOT2T': tot2t >= TOT2T_MIN
        }
        
        # Retorna todos os dados para a mensagem e o resultado final
        return {
            'checks': checks, 
            'dados': {'GAT': gat_pct, 'BTTS': btts_pct, 'GP': gp, 'GC': gc, 'TOT1T': tot1t, 'TOT2T': tot2t}
        }

    # 1. Checagem do Mandante (M) e Visitante (V)
    res_m = calcular_criterios(d_m, jm, 'casa')
    res_v = calcular_criterios(d_v, jv, 'fora')

    # 2. Veredito Final (Lógica Binária: 100% de Aprovação)
    passa_m = all(res_m['checks'].values())
    passa_v = all(res_v['checks'].values())
    
    is_aprovado = passa_m and passa_v

    # 3. Montagem do Resultado
    prob_media = (res_m['dados']['GAT'] + res_v['dados']['GAT']) / 2.0 if jm > 0 and jv > 0 else 0
    odd_justa_calc = 1/(prob_media/100.0) if prob_media > 0 else 999.0
    
    if is_aprovado:
        return {
            'status': '✅ **APROVADO: 100% FILTRO ESTRITO**', 
            'detalhes': f'Odd Justa Calculada: **{odd_justa_calc:.2f}**',
            'aprovado': True,
            'prob_media_ponderada': prob_media,
            'odd_justa': odd_justa_calc
        }
    else:
        # Detalhamento das Falhas
        falhas = []
        if not passa_m:
            for k, v in res_m['checks'].items():
                # Usa eval() para obter o valor da constante MIN
                min_val = eval(k + '_MIN') 
                if not v: falhas.append(f"• MANDANTE FALHA: {k} (Valor: {res_m['dados'][k]:.2f}, Mín: {min_val:.2f})")
        if not passa_v:
            for k, v in res_v['checks'].items():
                min_val = eval(k + '_MIN') 
                if not v: falhas.append(f"• VISITANTE FALHA: {k} (Valor: {res_v['dados'][k]:.2f}, Mín: {min_val:.2f})")
                
        return {
            'status': '❌ **REJEITADO (Falha no Critério Estrito)**', 
            'detalhes': "\n  - " + "\n  - ".join(falhas),
            'aprovado': False,
            'prob_media_ponderada': prob_media,
            'odd_justa': odd_justa_calc
        }

# Mantida a função antiga de cálculo de probabilidade para referência, mas não é usada no veredito final
def calcular_probabilidade_gat(d_mandante, d_visitante):
    jc_m = d_mandante.get("jogos_casa", 0)
    jf_v = d_visitante.get("jogos_fora", 0)
    p_default = 0.5 

    p_1t_m = (d_mandante.get("over05_1T_casa", 0) / jc_m) if jc_m > 0 else p_default
    p_1t_v = (d_visitante.get("over05_1T_fora", 0) / jf_v) if jf_v > 0 else p_default
    p_1t = (p_1t_m + p_1t_v) / 2 

    p_2t_m = (d_mandante.get("over05_2T_casa", 0) / jc_m) if jc_m > 0 else p_default
    p_2t_v = (d_visitante.get("over05_2T_fora", 0) / jf_v) if jf_v > 0 else p_default
    p_2t = (p_2t_m + p_2t_v) / 2 
    
    p_gat = p_1t * p_2t
    
    odd_justa = 1 / p_gat if p_gat > 0.01 else 999.0
    
    return p_gat, odd_justa


# =================================================================================
# 🤖 FUNÇÕES DO BOT: HANDLERS E FLUXOS 
# ... [O CÓDIGO AQUI É O MESMO QUE O ANTERIOR] ...
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "👋 Bem-vindo ao **Bot de Estatísticas de Confronto**!\n\n"
        "Selecione um comando para começar:\n"
        "• **/go** 📊: Inicia a análise estatística de um confronto."
    )
    await update.message.reply_text(text, parse_mode='Markdown')

async def listar_competicoes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    title = "📊 **Estatísticas de Confronto:** Escolha a Competição:"

    keyboard = []
    abas_list = list(LIGAS_MAP.keys())
    for i in range(0, len(abas_list), 3):
        row = []
        for aba in abas_list[i:i + 3]:
            row.append(InlineKeyboardButton(aba, callback_data=f"c:{aba}")) 
        keyboard.append(row)

    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if update.message:
        await update.message.reply_text(title, reply_markup=reply_markup, parse_mode='Markdown')
    else: 
        try:
            await update.callback_query.edit_message_text(title, reply_markup=reply_markup, parse_mode='Markdown')
        except BadRequest as e:
            logging.error(f"Erro de Markdown no menu de Ligas: {e}. Tentando fallback.")
            await update.effective_message.reply_text(title, reply_markup=reply_markup, parse_mode='Markdown')


async def selecionar_status(update: Update, context: ContextTypes.DEFAULT_TYPE, aba_code: str):
    """Apresenta o menu para escolher entre jogos AO VIVO e PRÓXIMOS."""
    title = f"⚽ **{aba_code}:** Selecione o Status da Partida:"

    keyboard = [
        [InlineKeyboardButton("🔴 AO VIVO", callback_data=f"STATUS|{aba_code}|LIVE")],
        [InlineKeyboardButton("📆 PRÓXIMOS JOGOS", callback_data=f"STATUS|{aba_code}|FUTURE")],
    ]
    keyboard.append([InlineKeyboardButton("⬅️ Voltar para Ligas", callback_data="VOLTAR_LIGA")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await update.callback_query.edit_message_text(title, reply_markup=reply_markup, parse_mode='Markdown')
    except BadRequest as e:
        logging.error(f"Erro de Markdown no menu de Status: {e}. Tentando fallback.")
        await update.effective_message.reply_text(title, reply_markup=reply_markup, parse_mode='Markdown')


async def listar_jogos_por_liga(update: Update, context: ContextTypes.DEFAULT_TYPE, aba_code: str, status_type: str):
    """
    Lista jogos baseada no status_type: LIVE (API) ou FUTURE (Planilha).
    """
    
    status_label = "AO VIVO" if status_type == "LIVE" else "PRÓXIMOS JOGOS"
    
    try:
        await update.callback_query.edit_message_text(
            f"⏳ **Buscando jogos {status_label} em {aba_code}...**", 
            parse_mode='Markdown'
        )
    except BadRequest as e:
        logging.error(f"Erro de Markdown (LIVE) no loading: {e}. Tentando fallback.")
        await update.effective_message.reply_text(
            f"⏳ **Buscando jogos {status_label} em {aba_code}...**", 
            parse_mode='Markdown'
        )
    except Exception:
        await update.effective_message.reply_text(
            f"⏳ **Buscando jogos {status_label} em {aba_code}...**", 
            parse_mode='Markdown'
        )
    
    jogos = []
    
    if status_type == "LIVE":
        jogos_raw = buscar_jogos(aba_code, "IN_PLAY")
        for jogo in jogos_raw:
            jogos.append({
                "Mandante_Nome": jogo['Mandante_Nome'],
                "Visitante_Nome": jogo['Visitante_Nome'],
                "Data_Hora": "AO VIVO", 
                "Matchday": 0, 
                "is_live": True,
                "score_m": jogo['Score_M'],
                "score_v": jogo['Score_V']
            })
            
    elif status_type == "FUTURE":
        jogos_raw = get_sheet_data_future(aba_code) 
        for jogo in jogos_raw:
             jogo["is_live"] = False
             jogo["score_m"] = 0
             jogo["score_v"] = 0
             jogos.append(jogo) 


    if not jogos:
        try:
            await update.effective_message.edit_text( 
                f"⚠️ **Nenhum jogo {status_label}** encontrado para **{aba_code}**.", 
                parse_mode='Markdown'
            )
        except Exception:
             await update.effective_message.reply_text( 
                f"⚠️ **Nenhum jogo {status_label}** encontrado para **{aba_code}**.", 
                parse_mode='Markdown'
            )
        
        keyboard = [
            [InlineKeyboardButton("⬅️ Mudar Status", callback_data=f"VOLTAR_STATUS|{aba_code}")],
            [InlineKeyboardButton("⬅️ Voltar para Ligas", callback_data="VOLTAR_LIGA")]
        ]
        await update.effective_message.reply_text("Opções:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')
        return
    
    
    if status_type == "FUTURE":
        def sort_key(j):
            try: return datetime.strptime(j['Data_Hora'][:16], '%Y-%m-%dT%H:%M')
            except: return datetime.max
        jogos.sort(key=sort_key)
    
    jogos_a_listar = jogos[:MAX_GAMES_LISTED]
    
    total_jogos_encontrados = len(jogos)
    
    if total_jogos_encontrados > MAX_GAMES_LISTED:
        matchday_label = f"{status_label} ({MAX_GAMES_LISTED} de {total_jogos_encontrados})"
    else:
        matchday_label = f"{status_label} ({total_jogos_encontrados} jogos)"

    keyboard = []
    
    for jogo in jogos_a_listar:
        try:
            M_full = jogo['Mandante_Nome']
            V_full = jogo['Visitante_Nome']
            
            M_safe = M_full
            V_safe = V_full
            
            if status_type == "LIVE":
                score_m = jogo['score_m']
                score_v = jogo['score_v']
                callback_data = f"JOGO|{aba_code}|{M_full}|{V_full}|LIVE|{score_m}|{score_v}"
                label = f"🔴 {M_full} {score_m} x {score_v} {V_full}"
            else: # FUTURE
                data_str = jogo['Data_Hora']
                try:
                    data_utc = datetime.strptime(data_str[:16], '%Y-%m-%dT%H:%M')
                    matchday_num = jogo['Matchday'] if jogo['Matchday'] > 0 else "N/A"
                    data_local = data_utc - timedelta(hours=3) 
                    data_label = data_local.strftime('%d/%m %H:%M')
                except ValueError:
                    data_label = data_str 
                
                label = f"({matchday_num}) {data_label} | {M_full} x {V_full}"
                callback_data = f"JOGO|{aba_code}|{M_full}|{V_full}|FUTURE|0|0"


            if len(callback_data.encode('utf-8')) > 64:
                M_safe = M_full.split(' ')[0][:8]
                V_safe = V_full.split(' ')[0][:8]
                if status_type == "LIVE":
                    callback_data = f"JOGO|{aba_code}|{M_safe}|{V_safe}|LIVE|{score_m}|{score_v}"
                    label = f"🔴 {M_full.split(' ')[0]} {score_m} x {score_v} {V_full.split(' ')[0]}"
                else:
                    callback_data = f"JOGO|{aba_code}|{M_safe}|{V_safe}|FUTURE|0|0"
                    label = f"({matchday_num}) {data_label} | {M_full.split(' ')[0]} x {V_full.split(' ')[0]}"

            keyboard.append([InlineKeyboardButton(label, callback_data=callback_data)])
            
        except Exception as e:
            logging.error(f"Erro ao processar jogo unificado: {e}")
            continue
        
    
    keyboard.append([InlineKeyboardButton("⬅️ Mudar Status", callback_data=f"VOLTAR_STATUS|{aba_code}")])
    keyboard.append([InlineKeyboardButton("⬅️ Voltar para Ligas", callback_data="VOLTAR_LIGA")])
        
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await update.effective_message.edit_text(
            f"**SELECIONE A PARTIDA** ({aba_code} - **{matchday_label}**):",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except BadRequest as e:
        logging.error(f"Erro de Markdown (LIVE) na lista: {e}. Tentando fallback.")
        await update.effective_message.reply_text(
            f"**SELECIONE A PARTIDA** ({aba_code} - **{matchday_label}**):",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
    except Exception:
         await update.effective_message.reply_text(
            f"**SELECIONE A PARTIDA** ({aba_code} - **{matchday_label}**):",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )


async def exibir_template_gat(update: Update, context: ContextTypes.DEFAULT_TYPE, mandante: str, visitante: str, aba_code: str, status_type: str, score_m: int, score_v: int):
    """Exibe os resultados do GAT, agora focados no Veredito Estrito."""
    
    try:
        await update.callback_query.edit_message_text(
            f"⏳ Calculando Probabilidade GAT Estrita para **{mandante} x {visitante}**...", 
            parse_mode='Markdown'
        )
    except BadRequest:
         await update.effective_message.reply_text(
            f"⏳ Calculando Probabilidade GAT Estrita para **{mandante} x {visitante}**...", 
            parse_mode='Markdown'
        )
    except Exception:
         await update.effective_message.reply_text(
            f"⏳ Calculando Probabilidade GAT Estrita para **{mandante} x {visitante}**...", 
            parse_mode='Markdown'
        )

    data_jogo_fmt = "(Data não encontrada)"
    is_live_game = (status_type == "LIVE")
    confronto_label = f"**{mandante} x {visitante}**"
    
    if is_live_game:
        data_jogo_fmt = f"🔴 AO VIVO: {score_m} x {score_v}"
        confronto_label = f"**{mandante} x {visitante}** ({score_m}x{score_v})"
    else:
        jogos_agendados = get_sheet_data_future(aba_code)
        for jogo in jogos_agendados:
            if jogo['Mandante_Nome'].startswith(mandante) and jogo['Visitante_Nome'].startswith(visitante):
                data_str = jogo['Data_Hora']
                try:
                    data_utc = datetime.strptime(data_str[:16], '%Y-%m-%dT%H:%M')
                    data_local = data_utc - timedelta(hours=3) # Conversão para Brasília
                    data_jogo_fmt = data_local.strftime('%d/%m/%Y - %H:%M')
                except ValueError: pass
                break


    # 1. Parâmetros e Busca de Estatísticas (M CASA vs V FORA)
    ultimos = 10 
    d_mandante = calcular_estatisticas_time(mandante, aba_code, ultimos, "casa")
    d_visitante = calcular_estatisticas_time(visitante, aba_code, ultimos, "fora")
    
    jc_m = d_mandante.get("jogos_casa", 0)
    jf_v = d_visitante.get("jogos_fora", 0)

    # 2. Executa a Análise Estrita (Seu novo Filtro)
    analise = analisar_confronto_estrito(d_mandante, d_visitante)
    
    prob_pct = f"{analise['prob_media_ponderada']:.1f}%"
    odd_justa_fmt = f"{analise['odd_justa']:.2f}"
    
    # 3. Montagem da Mensagem de Veredito
    aviso = f"Análise baseada nos Últimos {ultimos} jogos C/F."
    if jc_m < ultimos or jf_v < ultimos: 
         aviso += f" (M: {jc_m} | V: {jf_v})."

    mensagem_gat = (
        f"**\nFiltro Estrito: 100% de Aprovação (6 Critérios)\n**"
        f"| 🎯 Métrica | Detalhes |\n"
        f"| :--- | :--- |\n"
        f"| **🏆 CONFRONTO** | {confronto_label} |\n" 
        f"| **📅 DATA/STATUS** | **{data_jogo_fmt}** |\n"
        f"| **🔎 VEREDITO** | {analise['status']} |\n"
        f"| **📊 PROB. GAT** | **{prob_pct}** |\n"
        f"| **💰 ODD JUSTA** | **{odd_justa_fmt}** |\n\n"
        
        f"--- **DETALHES DA ANÁLISE ESTIMA (Piso)** ---\n"
        f"{aviso}\n"
        f"**Critérios Não Atendidos:**\n"
        f"{analise['detalhes']}"
    )

    try:
        await update.effective_message.edit_text(mensagem_gat, parse_mode='Markdown')
    except BadRequest:
        await update.effective_message.reply_text(mensagem_gat)
        
    keyboard = [
        [InlineKeyboardButton("⬅️ Voltar para Jogos", callback_data=f"STATUS|{aba_code}|{status_type}")]
    ]
    await update.effective_message.reply_text("Opções:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    
    try: await q.answer() 
    except: logging.warning("Não foi possível responder ao callback query.")

    try:
        if data.startswith("c:"): 
            _, aba_code = data.split(":")
            context.user_data["selected_aba"] = aba_code
            await selecionar_status(update, context, aba_code)
            return
        
        if data.startswith("STATUS|"):
            _, aba_code, status_type = data.split('|')
            await listar_jogos_por_liga(update, context, aba_code, status_type)
            return

        if data.startswith("JOGO|"): 
            parts = data.split('|')
            if len(parts) >= 6:
                _, aba_code, mandante, visitante, status_type, score_m_str, score_v_str = parts
                score_m = safe_int(score_m_str)
                score_v = safe_int(score_v_str)
            else: 
                _, aba_code, mandante, visitante = parts[:4]
                status_type, score_m, score_v = "FUTURE", 0, 0
            
            await exibir_template_gat(update, context, mandante, visitante, aba_code, status_type, score_m, score_v)
            return
            
        if data.startswith("VOLTAR_STATUS|"): 
            _, aba_code = data.split('|')
            await selecionar_status(update, context, aba_code)
            return

        if data == "VOLTAR_LIGA":
            await listar_competicoes(update, context)
            return
            
    except Exception as e:
        logging.error(f"ERRO NO CALLBACK HANDLER ({data}): {e}")
        await update.effective_message.reply_text(f"❌ Ocorreu um erro ao processar sua solicitação: {e}", parse_mode='Markdown')


def main():
    
    logging.info("Iniciando Bot...")
    
    # ❌ VERIFICAÇÃO CRÍTICA
    if not BOT_TOKEN:
        logging.critical("❌ O BOT NÃO PODE INICIAR: Variável de ambiente BOT_TOKEN não definida.")
        return
    if client is None:
        logging.critical("❌ O BOT NÃO PODE INICIAR: Cliente GSheets indisponível.")
        return
    
    
    application = ApplicationBuilder().token(BOT_TOKEN).build()
    
    # Handlers de Comando
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("go", listar_competicoes)) 

    # Handler de Callbacks (Menus e Ações)
    application.add_handler(CallbackQueryHandler(callback_handler))
    
    # Inicia a atualização periódica em um thread separado
    # Isso é crucial para manter os caches de futuros jogos e histórico atualizados.
    loop = asyncio.get_event_loop()
    loop.create_task(pre_carregar_cache_sheets()) # Pré-carrega caches antes do polling
    loop.create_task(atualizar_periodicamente(intervalo=3600)) # Atualiza a cada 1 hora (3600s)

    application.run_polling()
    print("\n✅ BOT DE ESTATÍSTICAS ONLINE. (Polling)\n")

if __name__ == '__main__':
    main()
