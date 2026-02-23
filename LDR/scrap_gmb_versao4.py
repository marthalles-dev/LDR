
import json
import csv
import pandas as pd
import re
import time
import random
import logging
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.common.action_chains import ActionChains

from bs4 import BeautifulSoup
import requests

# ============================
# CONFIGURAÇÃO DE LOGGING
# ============================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(f'scraping_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'),
        logging.StreamHandler()
    ]
)

# ============================
# CLASSE PRINCIPAL — v4.0
# ENRIQUECIMENTO DE DADOS DE EMPRESAS
# ============================

class ScraperEnriquecimento:
    """
    v4.0 — Mudanças em relação ao v3.2:
    ─────────────────────────────────────────────────────────────────────────
    ENTRADA
      • Suporte a CSV com colunas NOME_EMPRESA / SITE (além de JSON e Excel)
      • Compatibilidade retroativa com JSON {nome, dominio, ...}

    SAÍDA (XLSX)
      • NOME_EMPRESA, SITE, STATUS_SITE, TELEFONE, EMAIL
      • ENDERECO, CIDADE, ESTADO, CEP
      • CNPJ (reintroduzido), RESPONSAVEL
      • INSTAGRAM, FACEBOOK, WHATSAPP
      • NOTA_GOOGLE, NUM_AVALIACOES, DESCRICAO
      • FONTE (GMB / Site / Ambos / N/D)

    NOVAS FUNCIONALIDADES
      • STATUS_SITE: Ativo / Inativo / Bloqueado / Erro
      • Separação automática de endereço → CIDADE, ESTADO, CEP
      • Extração de CNPJ via regex
      • Extração de RESPONSAVEL (proprietário quando disponível)
      • NUM_AVALIACOES e DESCRICAO do GMB
      • Telefones e e-mails consolidados (vírgula) — sem split em colunas
      • Fallback http:// quando https:// falhar
      • Páginas internas: /contato /sobre /quem-somos /contact /about
      • STATUS_SITE = "Bloqueado" ao detectar Cloudflare/captcha
      • Lotes de até 100 empresas com pausa automática entre lotes
      • Prioridade de consolidação: GMB > Site > Google Search
    ─────────────────────────────────────────────────────────────────────────
    """

    LOTE_MAXIMO = 100

    def __init__(self, pasta_saida='resultados', headless=True):
        self.pasta_saida = Path(pasta_saida)
        self.criar_pasta_saida()
        self.headless  = headless
        self.driver    = None
        self.resultados = []

        self.redes_sociais_dominios = [
            'instagram.com', 'facebook.com', 'fb.com', 'twitter.com',
            'linkedin.com', 'youtube.com', 'tiktok.com', 'whatsapp.com',
            'wa.me', 'api.whatsapp.com'
        ]

        self.paginas_contato = [
            '/contato', '/contact', '/fale-conosco', '/fale_conosco',
            '/sobre', '/quem-somos', '/about', '/sobre-nos',
            '/atendimento', '/suporte'
        ]

        self.stats_seletores = {'telefone': {}, 'site': {}, 'endereco': {},
                                 'avaliacao': {}, 'horario': {}}

    # ──────────────────────────────────────────────
    # INFRAESTRUTURA
    # ──────────────────────────────────────────────

    def criar_pasta_saida(self):
        if not self.pasta_saida.exists():
            self.pasta_saida.mkdir(parents=True, exist_ok=True)
            logging.info(f"✓ Pasta criada: {self.pasta_saida.absolute()}")

    def configurar_navegador(self):
        options = Options()
        if self.headless:
            options.add_argument('--headless=new')

        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--start-maximized')
        options.add_argument('--disable-extensions')
        options.add_argument('--disable-infobars')

        user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36',
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36'
        ]
        options.add_argument(f'user-agent={random.choice(user_agents)}')
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)

        prefs = {
            "profile.default_content_setting_values.notifications": 2,
            "profile.default_content_setting_values.geolocation": 2
        }
        options.add_experimental_option("prefs", prefs)

        self.driver = webdriver.Chrome(options=options)
        self.driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
            'source': '''
                Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                Object.defineProperty(navigator, 'plugins',   { get: () => [1,2,3,4,5] });
                Object.defineProperty(navigator, 'languages',  { get: () => ['pt-BR','pt','en-US','en'] });
            '''
        })
        logging.info("✓ Navegador configurado (v4.0)")

    # ──────────────────────────────────────────────
    # LIMPEZA E NORMALIZAÇÃO
    # ──────────────────────────────────────────────

    def limpar_texto(self, texto):
        if not texto:
            return None
        texto = str(texto)
        emoji_re = re.compile(
            "[" "\U0001F600-\U0001F64F" "\U0001F300-\U0001F5FF"
            "\U0001F680-\U0001F6FF" "\U0001F1E0-\U0001F1FF"
            "\U00002702-\U000027B0" "\U000024C2-\U0001F251"
            "\U0001f926-\U0001f937" "\U00010000-\U0010ffff"
            "\u2640-\u2642" "\u2600-\u2B55" "\u200d"
            "\u23cf" "\u23e9" "\u231a" "\ufe0f" "\u3030" "]+",
            flags=re.UNICODE
        )
        texto = emoji_re.sub('', texto)
        texto = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', texto)
        texto = texto.replace('\n', ' ').replace('\r', '').replace('\t', ' ')
        texto = re.sub(r'\s+', ' ', texto).strip()
        return texto if texto else None

    def formatar_telefone(self, telefone):
        if not telefone:
            return None
        n = re.sub(r'[^\d]', '', str(telefone))
        if n.startswith('55') and len(n) > 11:
            n = n[2:]
        n = n.lstrip('0')
        if len(n) == 11:
            return f"({n[:2]}) {n[2:7]}-{n[7:]}"
        if len(n) == 10:
            return f"({n[:2]}) {n[2:6]}-{n[6:]}"
        if len(n) == 8:
            return f"{n[:4]}-{n[4:]}"
        return n if len(n) >= 8 else None

    def limpar_url(self, url):
        if not url:
            return None
        url = self.limpar_texto(url)
        if url and 'google.com' not in url and '?' in url and len(url) < 100:
            url = url.split('?')[0]
        return url

    def normalizar_dominio(self, url_ou_dominio):
        if not url_ou_dominio:
            return None
        s = str(url_ou_dominio).strip()
        if not s.startswith('http'):
            s = 'https://' + s
        try:
            parsed = urlparse(s)
            dom = parsed.netloc.lower().split(':')[0]
            dom = re.sub(r'^www\d*\.', '', dom)
            return dom if dom else None
        except Exception:
            return None

    def eh_rede_social(self, url):
        if not url:
            return False
        try:
            dom = urlparse(url).netloc.lower()
            return any(r in dom for r in self.redes_sociais_dominios)
        except Exception:
            return False

    def preparar_url(self, dominio):
        if not dominio:
            return None
        s = str(dominio).strip()
        if s.startswith('http://') or s.startswith('https://'):
            return s
        return f'https://{s}'

    # ──────────────────────────────────────────────
    # EXTRAÇÃO DE DADOS
    # ──────────────────────────────────────────────

    def extrair_telefones(self, texto):
        padroes = [
            r'\+?55\s*\(?\d{2}\)?\s*\d{4,5}[-\s]?\d{4}',
            r'\(?\d{2}\)?\s*\d{4,5}[-\s]?\d{4}',
            r'\d{2}\s*\d{4,5}[-\s]?\d{4}',
        ]
        founds = []
        for p in padroes:
            founds.extend(re.findall(p, str(texto)))
        limpos = []
        for t in founds:
            f = self.formatar_telefone(t)
            if f and f not in limpos:
                limpos.append(f)
        return limpos

    def extrair_emails(self, texto):
        padrao = r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
        invalidos = ['example.com', 'test.com', 'domain.com', 'email.com',
                     'sentry.io', 'sentry.wixpress.com', 'amazonaws.com']
        matches = re.findall(padrao, str(texto))
        return [
            m.lower() for m in matches
            if not any(inv in m.lower() for inv in invalidos)
        ]

    def extrair_cnpj(self, texto):
        padrao = r'\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}'
        matches = re.findall(padrao, str(texto))
        if matches:
            cnpj = matches[0]
            nums = re.sub(r'[^\d]', '', cnpj)
            if len(nums) == 14:
                return f"{nums[:2]}.{nums[2:5]}.{nums[5:8]}/{nums[8:12]}-{nums[12:]}"
        return None

    def extrair_cep(self, texto):
        padrao = r'\d{5}-?\d{3}'
        matches = re.findall(padrao, str(texto))
        if matches:
            cep = re.sub(r'[^\d]', '', matches[0])
            return f"{cep[:5]}-{cep[5:]}" if len(cep) == 8 else None
        return None

    def extrair_redes_sociais(self, html):
        redes = {'instagram': None, 'facebook': None, 'whatsapp': None}
        padroes = {
            'instagram': r'(?:https?://)?(?:www\.)?instagram\.com/[a-zA-Z0-9_\.]+',
            'facebook':  r'(?:https?://)?(?:www\.)?facebook\.com/[a-zA-Z0-9\.]+',
            'whatsapp':  r'(?:https?://)?(?:wa\.me|api\.whatsapp\.com)/[\d]+'
        }
        for rede, padrao in padroes.items():
            m = re.search(padrao, str(html), re.IGNORECASE)
            if m:
                redes[rede] = self.limpar_url(m.group(0))
        return redes

    # ──────────────────────────────────────────────
    # PARSING DE ENDEREÇO
    # ──────────────────────────────────────────────

    # UFs do Brasil para detecção
    _UFS = {
        'AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO',
        'MA', 'MT', 'MS', 'MG', 'PA', 'PB', 'PR', 'PE', 'PI',
        'RJ', 'RN', 'RS', 'RO', 'RR', 'SC', 'SP', 'SE', 'TO'
    }

    def parsear_endereco(self, endereco_bruto):
        """
        Tenta extrair CIDADE, ESTADO, CEP de um endereço bruto.
        Retorna dict com chaves: endereco_completo, cidade, estado, cep
        """
        resultado = {
            'endereco_completo': self.limpar_texto(endereco_bruto),
            'cidade': None,
            'estado': None,
            'cep': None
        }

        if not endereco_bruto:
            return resultado

        texto = str(endereco_bruto)

        # CEP
        resultado['cep'] = self.extrair_cep(texto)

        # UF — procurar padrão ", XX" ou "- XX" no final
        m_uf = re.search(r'[,\-\s]\s*([A-Z]{2})\s*(?:\d{5}|$)', texto)
        if m_uf and m_uf.group(1) in self._UFS:
            resultado['estado'] = m_uf.group(1)

        # Cidade — heurística: palavra(s) antes da UF
        # Ex: "Rua Fulano, 123 - São Paulo, SP 01310-100"
        if resultado['estado']:
            padrao_cidade = (
                r'[,\-]\s*([\wÀ-ÿ][\w\sÀ-ÿ]{1,40}?)\s*[,\-]\s*'
                + re.escape(resultado['estado'])
            )
            m_cidade = re.search(padrao_cidade, texto)
            if m_cidade:
                resultado['cidade'] = self.limpar_texto(m_cidade.group(1))
        else:
            # Fallback: tudo depois da última vírgula
            partes = texto.rsplit(',', 1)
            if len(partes) == 2:
                candidato = partes[1].strip()
                # Verificar se parece UF + cidade
                m_uf2 = re.search(r'([A-Z]{2})\s*$', candidato)
                if m_uf2 and m_uf2.group(1) in self._UFS:
                    resultado['estado'] = m_uf2.group(1)
                    cidade_candidata = candidato[:m_uf2.start()].strip().rstrip(',- ')
                    if cidade_candidata:
                        resultado['cidade'] = self.limpar_texto(cidade_candidata)

        return resultado

    # ──────────────────────────────────────────────
    # SCROLL LAZY-LOAD
    # ──────────────────────────────────────────────

    def scroll_lazy_load(self, scroll_pausas=3, tipo='pagina'):
        try:
            if tipo == 'painel':
                seletores = ['[role="main"]', '.m6QErb', '[aria-label*="Resultados"]', '.y4nLDd']
                painel = None
                for s in seletores:
                    try:
                        painel = self.driver.find_element(By.CSS_SELECTOR, s)
                        break
                    except Exception:
                        continue
                if painel:
                    for i in range(scroll_pausas):
                        self.driver.execute_script(
                            f"arguments[0].scrollTop = arguments[0].scrollHeight * {(i+1)/scroll_pausas}", painel)
                        time.sleep(random.uniform(0.5, 1.0))
                    self.driver.execute_script("arguments[0].scrollTop = 0", painel)
                    time.sleep(0.3)
                    return True
                tipo = 'pagina'

            if tipo == 'pagina':
                h = self.driver.execute_script("return document.body.scrollHeight")
                for i in range(scroll_pausas):
                    self.driver.execute_script(f"window.scrollTo(0, {int(h*(i+1)/scroll_pausas)});")
                    time.sleep(random.uniform(0.4, 0.8))
                self.driver.execute_script("window.scrollTo(0, 0);")
                time.sleep(0.3)
                return True
        except Exception as e:
            logging.warning(f"  ⚠️ Scroll: {e}")
            return False

    # ──────────────────────────────────────────────
    # VERIFICAÇÃO DE STATUS DO SITE
    # ──────────────────────────────────────────────

    def verificar_status_site(self, url):
        """
        Verifica se o site está ativo, inativo ou bloqueado.
        Tenta https:// primeiro; se falhar, tenta http://.
        Retorna: (url_funcionando, status)
        """
        urls_tentar = []
        if url.startswith('http://') or url.startswith('https://'):
            urls_tentar.append(url)
            # alternativa com protocolo oposto
            alt = url.replace('https://', 'http://') if url.startswith('https://')                   else url.replace('http://', 'https://')
            urls_tentar.append(alt)
        else:
            urls_tentar = [f'https://{url}', f'http://{url}']

        headers = {
            'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '                           'AppleWebKit/537.36 (KHTML, like Gecko) '                           'Chrome/132.0.0.0 Safari/537.36')
        }

        for u in urls_tentar:
            try:
                r = requests.get(u, headers=headers, timeout=10,
                                 allow_redirects=True, verify=False)
                html_lower = r.text.lower()
                if any(bloq in html_lower for bloq in
                       ['cloudflare', 'captcha', 'access denied',
                        '403 forbidden', 'bot detection']):
                    return u, 'Bloqueado'
                if r.status_code < 400:
                    return u, 'Ativo'
                if r.status_code in (404, 410):
                    return u, 'Inativo'
                return u, f'Erro {r.status_code}'
            except requests.exceptions.SSLError:
                continue
            except requests.exceptions.ConnectionError:
                continue
            except Exception:
                continue

        return urls_tentar[0], 'Inativo'

    # ──────────────────────────────────────────────
    # SCRAPING DO GOOGLE MEU NEGÓCIO (GMB)
    # ──────────────────────────────────────────────

    def buscar_gmb(self, nome_empresa):
        """
        Busca dados do Google Meu Negócio pela razão social.
        Retorna dict com todos os campos do GMB.
        """
        try:
            termo = quote_plus(nome_empresa)
            url   = f"https://www.google.com/search?q={termo}"
            self.driver.get(url)
            time.sleep(random.uniform(3, 5))
            self.scroll_lazy_load(scroll_pausas=3, tipo='painel')

            try:
                WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR,
                        '[role="main"], .y4nLDd, .m6QErb'))
                )
            except TimeoutException:
                logging.warning("  ⚠️ Painel GMB não detectado")

            html  = self.driver.page_source
            soup  = BeautifulSoup(html, 'html.parser')
            dados = {
                'telefones':       [],
                'emails':          [],
                'site_gmb':        None,
                'endereco_bruto':  None,
                'nota':            None,
                'num_avaliacoes':  None,
                'descricao':       None,
                'responsavel':     None,
                'redes_sociais':   {'instagram': None, 'facebook': None, 'whatsapp': None}
            }

            # ── Telefones ───────────────────────────────────────────
            seletores_tel = [
                '[data-phone-number]', '[data-dtype="d3ph"]',
                'span[aria-label*="Telefone"]', 'span[aria-label*="Phone"]',
                'a[href^="tel:"]', 'button[aria-label*="Ligar"]',
                '.LrzXr', '.y4nLDd span[role="text"]'
            ]
            for s in seletores_tel:
                try:
                    for el in self.driver.find_elements(By.CSS_SELECTOR, s):
                        txt = (el.text or
                               el.get_attribute('data-phone-number') or
                               el.get_attribute('aria-label') or
                               el.get_attribute('href') or '')
                        dados['telefones'].extend(self.extrair_telefones(txt))
                except Exception:
                    pass
            dados['telefones'] = list(dict.fromkeys(dados['telefones']))

            # ── Site GMB ────────────────────────────────────────────
            seletores_site = [
                'a[data-tooltip*="website"]', 'a[data-tooltip*="Abrir website"]',
                'a[aria-label*="Website"]', '[data-dtype="d3website"] a',
                'a.CL9Uqc'
            ]
            for s in seletores_site:
                try:
                    for el in self.driver.find_elements(By.CSS_SELECTOR, s):
                        u = el.get_attribute('href')
                        if u and not self.eh_rede_social(u) and 'google.com' not in u:
                            dados['site_gmb'] = self.limpar_url(u)
                            break
                except Exception:
                    pass
                if dados['site_gmb']:
                    break

            # ── Endereço ────────────────────────────────────────────
            seletores_end = [
                '[data-item-id*="address"]', '[data-dtype="d3adr"]',
                'span[aria-label*="Endereço"]', 'span[aria-label*="Address"]'
            ]
            for s in seletores_end:
                try:
                    els = self.driver.find_elements(By.CSS_SELECTOR, s)
                    if els:
                        t = self.limpar_texto(els[0].text)
                        if t and len(t) > 8:
                            dados['endereco_bruto'] = t
                            break
                except Exception:
                    pass

            # ── Nota ────────────────────────────────────────────────
            seletores_nota = [
                'span[aria-label*="estrelas"]', 'span[aria-label*="stars"]',
                '.Aq14fc', 'span[aria-label*="Classificação"]'
            ]
            for s in seletores_nota:
                try:
                    els = self.driver.find_elements(By.CSS_SELECTOR, s)
                    if els:
                        txt = els[0].get_attribute('aria-label') or els[0].text
                        m   = re.search(r'(\d+[,.]?\d*)\s*estrelas?', str(txt), re.I)
                        if m:
                            dados['nota'] = m.group(1).replace(',', '.')
                            break
                except Exception:
                    pass

            # ── Número de avaliações ─────────────────────────────────
            seletores_aval = [
                'span[aria-label*="avaliações"]',
                'span[aria-label*="reviews"]',
                '.hqzQac span', '.jdzyldT'
            ]
            for s in seletores_aval:
                try:
                    els = self.driver.find_elements(By.CSS_SELECTOR, s)
                    for el in els:
                        txt = el.get_attribute('aria-label') or el.text or ''
                        m   = re.search(r'([\d\.]+)\s*avalia', str(txt), re.I)
                        if m:
                            dados['num_avaliacoes'] = m.group(1)
                            break
                        # Tentar extrair número puro
                        nums = re.findall(r'\d+', txt)
                        if nums:
                            dados['num_avaliacoes'] = nums[0]
                            break
                    if dados['num_avaliacoes']:
                        break
                except Exception:
                    pass

            # Fallback: busca no HTML por padrão "(NNN)" ou "NNN avaliações"
            if not dados['num_avaliacoes']:
                m = re.search(r'(\d[\d\.]*)\s*avalia[çc][õo]es', html, re.I)
                if m:
                    dados['num_avaliacoes'] = m.group(1)

            # ── Descrição ───────────────────────────────────────────
            seletores_desc = [
                '.yDYNvb', '[data-attrid*="description"]',
                '.kno-rdesc span', '.PZPZlf'
            ]
            for s in seletores_desc:
                try:
                    els = self.driver.find_elements(By.CSS_SELECTOR, s)
                    if els:
                        t = self.limpar_texto(els[0].text)
                        if t and len(t) > 20:
                            dados['descricao'] = t[:300]
                            break
                except Exception:
                    pass

            # ── Redes sociais (fallback HTML) ─────────────────────────
            redes = self.extrair_redes_sociais(html)
            for k, v in redes.items():
                if v:
                    dados['redes_sociais'][k] = v

            # ── E-mails (fallback HTML) ──────────────────────────────
            dados['emails'] = list(dict.fromkeys(self.extrair_emails(html)))

            logging.info(f"  ✓ GMB — tel:{len(dados['telefones'])} "
                         f"site:{bool(dados['site_gmb'])} "
                         f"nota:{dados['nota']} aval:{dados['num_avaliacoes']}")
            return dados

        except Exception as e:
            logging.error(f"  ✗ Erro GMB: {e}")
            return None

    # ──────────────────────────────────────────────
    # SCRAPING DO SITE DA EMPRESA
    # ──────────────────────────────────────────────

    def scraping_site(self, url_base):
        """
        Faz scraping da home e das páginas de contato do site.
        Retorna dict com telefones, emails, cnpj, responsavel, redes, descricao.
        """
        dados = {
            'telefones':  [],
            'emails':     [],
            'cnpj':       None,
            'responsavel':None,
            'redes':      {'instagram': None, 'facebook': None, 'whatsapp': None},
            'descricao':  None
        }

        paginas_visitar = [url_base] + [
            url_base.rstrip('/') + p for p in self.paginas_contato
        ]

        for url in paginas_visitar:
            try:
                self.driver.get(url)
                time.sleep(random.uniform(1.5, 2.5))
                self.scroll_lazy_load(scroll_pausas=2, tipo='pagina')
                html = self.driver.page_source
                soup = BeautifulSoup(html, 'html.parser')

                # Verificar bloqueio
                html_lower = html.lower()
                if any(b in html_lower for b in ['cloudflare', 'captcha', 'access denied']):
                    logging.warning(f"  ⚠️ Bloqueio detectado em {url}")
                    break

                # Extrair dados
                novos_tels = self.extrair_telefones(html)
                dados['telefones'] += novos_tels

                novos_emails = self.extrair_emails(html)
                dados['emails'] += novos_emails

                if not dados['cnpj']:
                    dados['cnpj'] = self.extrair_cnpj(html)

                # Responsável — heurística: "Proprietário:", "Responsável:", "Dr.", "CEO:"
                if not dados['responsavel']:
                    for padrao in [
                        r'(?:Proprietário|Responsável|Sócio|CEO|Diretor)[:\s]+([A-ZÁÉÍÓÚÃÕÀÂÊÔÇÑ][a-záéíóúãõàâêôçñ]+(?: [A-ZÁÉÍÓÚÃÕÀÂÊÔÇÑ][a-záéíóúãõàâêôçñ]+){1,3})',
                        r'(?:Dr\.|Dra\.)[\s]+([A-ZÁÉÍÓÚÃÕÀÂÊÔÇÑ][a-záéíóúãõàâêôçñ]+(?: [A-ZÁÉÍÓÚÃÕÀÂÊÔÇÑ][a-záéíóúãõàâêôçñ]+){1,3})'
                    ]:
                        m = re.search(padrao, html)
                        if m:
                            dados['responsavel'] = self.limpar_texto(m.group(1))
                            break

                # Redes sociais
                redes_pag = self.extrair_redes_sociais(html)
                for k, v in redes_pag.items():
                    if v and not dados['redes'][k]:
                        dados['redes'][k] = v

                # Descrição (meta description ou primeiro parágrafo relevante)
                if not dados['descricao']:
                    meta = soup.find('meta', attrs={'name': 'description'})
                    if meta and meta.get('content'):
                        dados['descricao'] = self.limpar_texto(meta['content'])[:300]
                    else:
                        paras = soup.find_all('p')
                        for p in paras:
                            t = self.limpar_texto(p.get_text())
                            if t and len(t) > 40:
                                dados['descricao'] = t[:300]
                                break

            except Exception as e:
                logging.warning(f"  ⚠️ Erro em {url}: {e}")
                continue

        dados['telefones'] = list(dict.fromkeys(dados['telefones']))
        dados['emails']    = list(dict.fromkeys(dados['emails']))
        return dados

    # ──────────────────────────────────────────────
    # MÉTODO PRINCIPAL — PROCESSAR UMA EMPRESA
    # ──────────────────────────────────────────────

    def processar_empresa(self, nome_empresa, site):
        """
        Fluxo principal:
          1. Verificar status do site
          2. Scraping do site (se ativo)
          3. Buscar GMB
          4. Consolidar com prioridade GMB > Site
        """
        logging.info(f"🏢 {nome_empresa} | {site}")

        resultado = {
            'NOME_EMPRESA':    self.limpar_texto(nome_empresa) or 'N/D',
            'SITE':            site or 'N/D',
            'STATUS_SITE':     'N/D',
            'TELEFONE':        'N/D',
            'EMAIL':           'N/D',
            'ENDERECO':        'N/D',
            'CIDADE':          'N/D',
            'ESTADO':          'N/D',
            'CEP':             'N/D',
            'CNPJ':            'N/D',
            'RESPONSAVEL':     'N/D',
            'INSTAGRAM':       'N/D',
            'FACEBOOK':        'N/D',
            'WHATSAPP':        'N/D',
            'NOTA_GOOGLE':     'N/D',
            'NUM_AVALIACOES':  'N/D',
            'DESCRICAO':       'N/D',
            'FONTE':           'N/D'
        }

        dados_site = None
        dados_gmb  = None
        fontes     = []

        # ── 1. STATUS E SCRAPING DO SITE ─────────────────────────
        if site and str(site).strip().lower() not in ('', 'n/d', 'nan', 'none'):
            url_prep = self.preparar_url(str(site).strip())
            url_ok, status = self.verificar_status_site(url_prep)
            resultado['STATUS_SITE'] = status
            logging.info(f"  🌐 Status: {status}")

            if status == 'Ativo':
                dados_site = self.scraping_site(url_ok)
                if dados_site:
                    fontes.append('Site')
            elif status == 'Bloqueado':
                logging.warning(f"  🔒 Site bloqueado — usando apenas GMB")
        else:
            resultado['STATUS_SITE'] = 'Sem site informado'

        # ── 2. BUSCA GMB ─────────────────────────────────────────
        dados_gmb = self.buscar_gmb(nome_empresa)
        if dados_gmb:
            fontes.append('Google')

        # ── 3. CONSOLIDAÇÃO (prioridade GMB > Site) ───────────────

        # Telefones — GMB primeiro, depois site
        tels = []
        if dados_gmb:
            tels += dados_gmb.get('telefones', [])
        if dados_site:
            for t in dados_site.get('telefones', []):
                if t not in tels:
                    tels.append(t)
        resultado['TELEFONE'] = ', '.join(tels) if tels else 'N/D'

        # Emails — GMB primeiro, depois site
        emails = []
        if dados_gmb:
            emails += dados_gmb.get('emails', [])
        if dados_site:
            for e in dados_site.get('emails', []):
                if e not in emails:
                    emails.append(e)
        resultado['EMAIL'] = ', '.join(emails) if emails else 'N/D'

        # Endereço
        end_bruto = None
        if dados_gmb and dados_gmb.get('endereco_bruto'):
            end_bruto = dados_gmb['endereco_bruto']
        if end_bruto:
            parsed = self.parsear_endereco(end_bruto)
            resultado['ENDERECO'] = parsed['endereco_completo'] or 'N/D'
            resultado['CIDADE']   = parsed['cidade'] or 'N/D'
            resultado['ESTADO']   = parsed['estado'] or 'N/D'
            resultado['CEP']      = parsed['cep']    or 'N/D'

        # CNPJ — site tem mais chance de ter
        cnpj = None
        if dados_site and dados_site.get('cnpj'):
            cnpj = dados_site['cnpj']
        resultado['CNPJ'] = cnpj or 'N/D'

        # Responsável
        resp = None
        if dados_site and dados_site.get('responsavel'):
            resp = dados_site['responsavel']
        resultado['RESPONSAVEL'] = resp or 'N/D'

        # Redes sociais — GMB primeiro, site completa
        instagram = (dados_gmb or {}).get('redes_sociais', {}).get('instagram')                     or (dados_site or {}).get('redes', {}).get('instagram')
        facebook  = (dados_gmb or {}).get('redes_sociais', {}).get('facebook')                     or (dados_site or {}).get('redes', {}).get('facebook')
        whatsapp  = (dados_gmb or {}).get('redes_sociais', {}).get('whatsapp')                     or (dados_site or {}).get('redes', {}).get('whatsapp')

        resultado['INSTAGRAM'] = instagram or 'N/D'
        resultado['FACEBOOK']  = facebook  or 'N/D'
        resultado['WHATSAPP']  = whatsapp  or 'N/D'

        # Nota e avaliações — só GMB
        if dados_gmb:
            resultado['NOTA_GOOGLE']    = dados_gmb.get('nota')          or 'N/D'
            resultado['NUM_AVALIACOES'] = dados_gmb.get('num_avaliacoes') or 'N/D'

        # Descrição — GMB > Site
        descricao = None
        if dados_gmb and dados_gmb.get('descricao'):
            descricao = dados_gmb['descricao']
        elif dados_site and dados_site.get('descricao'):
            descricao = dados_site['descricao']
        resultado['DESCRICAO'] = descricao or 'N/D'

        # Fonte
        resultado['FONTE'] = ' + '.join(fontes) if fontes else 'N/D'

        logging.info(f"  ✅ Concluído | Fonte: {resultado['FONTE']}")
        return resultado

    # ──────────────────────────────────────────────
    # PROCESSAMENTO EM LOTE
    # ──────────────────────────────────────────────

    def processar_lista(self, empresas, delay=3):
        """
        Processa lista de empresas em lotes de até LOTE_MAXIMO.
        Cada item deve ter: nome_empresa, site
        """
        self.configurar_navegador()
        total = len(empresas)
        logging.info(f"🚀 {total} empresas | lotes de {self.LOTE_MAXIMO}")

        for idx, item in enumerate(empresas, 1):
            nome = str(item.get('nome_empresa') or item.get('nome') or '').strip()
            site = str(item.get('site')         or item.get('dominio') or '').strip()

            print(f"\n{'='*70}")
            print(f"[{idx}/{total}] {nome}")
            if site:
                print(f"         Site: {site}")
            print(f"{'='*70}")

            resultado = self.processar_empresa(nome, site)
            self.resultados.append(resultado)

            # Pausa entre lotes
            if idx % self.LOTE_MAXIMO == 0 and idx < total:
                logging.info(f"⏸️  Lote {idx//self.LOTE_MAXIMO} concluído — pausa de 30s")
                time.sleep(30)
            elif idx < total:
                d = random.uniform(delay, delay * 1.5)
                logging.info(f"⏳ {d:.1f}s...")
                time.sleep(d)

        self.driver.quit()
        logging.info("✅ Processamento concluído!")

    # ──────────────────────────────────────────────
    # EXPORTAÇÃO
    # ──────────────────────────────────────────────

    def exportar_resultados(self, nome_arquivo=None):
        if not self.resultados:
            logging.warning("Nenhum resultado para exportar")
            return None

        df = pd.DataFrame(self.resultados)

        colunas_ordem = [
            'NOME_EMPRESA', 'SITE', 'STATUS_SITE', 'TELEFONE', 'EMAIL',
            'ENDERECO', 'CIDADE', 'ESTADO', 'CEP',
            'CNPJ', 'RESPONSAVEL',
            'INSTAGRAM', 'FACEBOOK', 'WHATSAPP',
            'NOTA_GOOGLE', 'NUM_AVALIACOES', 'DESCRICAO', 'FONTE'
        ]
        df = df[[c for c in colunas_ordem if c in df.columns]]

        if not nome_arquivo:
            nome_arquivo = f"enriquecimento_v40_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        caminho = self.pasta_saida / f"{nome_arquivo}.xlsx"

        try:
            with pd.ExcelWriter(caminho, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='Empresas')
                wb  = writer.book
                ws  = writer.sheets['Empresas']

                from openpyxl.styles import PatternFill, Font, Alignment

                cores = {
                    'identificacao': 'BDD7EE',   # azul
                    'status':        'D9E1F2',   # roxo claro
                    'contato':       'C6EFCE',   # verde
                    'localizacao':   'FCE4D6',   # laranja claro
                    'digital':       'FFF2CC',   # amarelo
                    'google':        'EDEDED',   # cinza
                    'descricao':     'E2EFDA'    # verde claro
                }

                mapa_cor = {
                    'NOME_EMPRESA':   'identificacao',
                    'SITE':           'identificacao',
                    'STATUS_SITE':    'status',
                    'TELEFONE':       'contato',
                    'EMAIL':          'contato',
                    'ENDERECO':       'localizacao',
                    'CIDADE':         'localizacao',
                    'ESTADO':         'localizacao',
                    'CEP':            'localizacao',
                    'CNPJ':           'status',
                    'RESPONSAVEL':    'status',
                    'INSTAGRAM':      'digital',
                    'FACEBOOK':       'digital',
                    'WHATSAPP':       'digital',
                    'NOTA_GOOGLE':    'google',
                    'NUM_AVALIACOES': 'google',
                    'DESCRICAO':      'descricao',
                    'FONTE':          'status'
                }

                for col_idx, col_name in enumerate(df.columns, 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.font      = Font(bold=True, size=11)
                    cell.alignment = Alignment(horizontal='center', vertical='center')
                    cor_key        = mapa_cor.get(col_name, 'google')
                    hex_cor        = cores.get(cor_key, 'EDEDED')
                    cell.fill      = PatternFill(start_color=hex_cor,
                                                 end_color=hex_cor,
                                                 fill_type='solid')

                ws.freeze_panes = 'A2'

                for col in ws.columns:
                    max_len = max((len(str(c.value)) for c in col if c.value), default=10)
                    ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 60)

            total = len(self.resultados)
            ativo   = sum(1 for r in self.resultados if r['STATUS_SITE'] == 'Ativo')
            inativo = sum(1 for r in self.resultados if 'Inativo' in str(r['STATUS_SITE']))
            bloq    = sum(1 for r in self.resultados if r['STATUS_SITE'] == 'Bloqueado')
            com_tel = sum(1 for r in self.resultados if r['TELEFONE'] != 'N/D')
            com_em  = sum(1 for r in self.resultados if r['EMAIL']    != 'N/D')
            com_cn  = sum(1 for r in self.resultados if r['CNPJ']     != 'N/D')

            print(f"\n{'='*70}")
            print(f"✅ EXPORTAÇÃO CONCLUÍDA — v4.0 ENRIQUECIMENTO DE DADOS")
            print(f"{'='*70}")
            print(f"📂 {caminho.absolute()}")
            print(f"\n📊 ESTATÍSTICAS:")
            print(f"   Total:               {total}")
            print(f"   🟢 Site Ativo:       {ativo}")
            print(f"   🔴 Site Inativo:     {inativo}")
            print(f"   🔒 Bloqueado:        {bloq}")
            print(f"   📞 Com Telefone:     {com_tel}")
            print(f"   📧 Com E-mail:       {com_em}")
            print(f"   🏛️  Com CNPJ:         {com_cn}")
            print(f"\n⏰ {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
            print(f"{'='*70}\n")

            return str(caminho.absolute())

        except Exception as e:
            logging.error(f"Erro ao exportar: {e}")
            return None

    # ──────────────────────────────────────────────
    # PREVIEW
    # ──────────────────────────────────────────────

    def visualizar_resultados(self, n=5):
        if not self.resultados:
            return
        print(f"\n{'='*70}")
        print("PREVIEW — v4.0 ENRIQUECIMENTO DE DADOS")
        print(f"{'='*70}")
        for i, r in enumerate(self.resultados[:n], 1):
            print(f"\n{i}. {r['NOME_EMPRESA']}")
            print(f"   Status Site:   {r['STATUS_SITE']}")
            print(f"   Telefone:      {r['TELEFONE']}")
            print(f"   Email:         {r['EMAIL']}")
            print(f"   Endereço:      {r['ENDERECO']}")
            print(f"   Cidade/UF:     {r['CIDADE']} / {r['ESTADO']}")
            print(f"   CEP:           {r['CEP']}")
            print(f"   CNPJ:          {r['CNPJ']}")
            print(f"   Nota Google:   {r['NOTA_GOOGLE']} ({r['NUM_AVALIACOES']} avaliações)")
            print(f"   Instagram:     {r['INSTAGRAM']}")
            print(f"   WhatsApp:      {r['WHATSAPP']}")
            print(f"   Fonte:         {r['FONTE']}")
        if len(self.resultados) > n:
            print(f"\n... e mais {len(self.resultados)-n} empresas")
        print(f"{'='*70}\n")

    # ──────────────────────────────────────────────
    # TESTE DE SELETORES
    # ──────────────────────────────────────────────

    def testar_seletores(self, nome_empresa_teste):
        print(f"\n{'='*70}")
        print(f"🧪 TESTE DE SELETORES — v4.0")
        print(f"Empresa: {nome_empresa_teste}")
        print(f"{'='*70}")
        self.configurar_navegador()
        try:
            dados = self.buscar_gmb(nome_empresa_teste)
            if dados:
                print(f"\n📞 Telefones:       {dados['telefones']}")
                print(f"🌐 Site GMB:        {dados['site_gmb']}")
                print(f"📍 Endereço:        {dados['endereco_bruto']}")
                print(f"⭐ Nota:            {dados['nota']}")
                print(f"💬 Avaliações:      {dados['num_avaliacoes']}")
                print(f"📝 Descrição:       {str(dados['descricao'])[:80]}...")
                print(f"📧 E-mails:         {dados['emails']}")
                print(f"📱 Instagram:       {dados['redes_sociais']['instagram']}")
        finally:
            self.driver.quit()

# ============================
# FUNÇÕES AUXILIARES DE CARGA
# ============================

def carregar_csv(caminho):
    """
    Carrega CSV com colunas NOME_EMPRESA e SITE (case-insensitive).
    Retorna lista de dicts com chaves nome_empresa e site.
    """
    try:
        df = pd.read_csv(caminho, encoding='utf-8', dtype=str)
        df.columns = [c.strip().upper() for c in df.columns]

        # Mapear variações
        for alias in ['NOME_EMPRESA', 'NOME', 'RAZAO_SOCIAL', 'EMPRESA', 'COMPANY']:
            if alias in df.columns:
                df.rename(columns={alias: 'NOME_EMPRESA'}, inplace=True)
                break

        for alias in ['SITE', 'DOMINIO', 'URL', 'WEBSITE']:
            if alias in df.columns:
                df.rename(columns={alias: 'SITE'}, inplace=True)
                break

        dados = []
        for _, row in df.iterrows():
            dados.append({
                'nome_empresa': str(row.get('NOME_EMPRESA', '')).strip(),
                'site':         str(row.get('SITE', '')).strip()
            })

        logging.info(f"✓ CSV carregado: {len(dados)} empresas")
        return dados
    except Exception as e:
        logging.error(f"Erro ao carregar CSV: {e}")
        return None

def carregar_json(caminho):
    """Carrega JSON. Aceita campos nome/nome_empresa e dominio/site."""
    try:
        with open(caminho, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        dados = []
        for item in raw:
            dados.append({
                'nome_empresa': item.get('nome_empresa') or item.get('nome', ''),
                'site':         item.get('site') or item.get('dominio', '')
            })
        logging.info(f"✓ JSON carregado: {len(dados)} empresas")
        return dados
    except Exception as e:
        logging.error(f"Erro ao carregar JSON: {e}")
        return None

def carregar_excel(caminho):
    """Carrega Excel. Aceita variações de nome de coluna."""
    try:
        df = pd.read_excel(caminho, dtype=str)
        df.columns = [c.strip().upper() for c in df.columns]

        for alias in ['NOME_EMPRESA', 'NOME', 'RAZAO_SOCIAL', 'EMPRESA']:
            if alias in df.columns:
                df.rename(columns={alias: 'NOME_EMPRESA'}, inplace=True)
                break

        for alias in ['SITE', 'DOMINIO', 'URL', 'WEBSITE']:
            if alias in df.columns:
                df.rename(columns={alias: 'SITE'}, inplace=True)
                break

        dados = []
        for _, row in df.iterrows():
            dados.append({
                'nome_empresa': str(row.get('NOME_EMPRESA', '')).strip(),
                'site':         str(row.get('SITE', '')).strip()
            })
        logging.info(f"✓ Excel carregado: {len(dados)} empresas")
        return dados
    except Exception as e:
        logging.error(f"Erro ao carregar Excel: {e}")
        return None

# ============================
# EXECUÇÃO PRINCIPAL
# ============================

def main():
    print("""
╔══════════════════════════════════════════════════════════════════════╗
║   ENRIQUECIMENTO DE DADOS DE EMPRESAS — v4.0                        ║
║   ✅ Entrada: CSV (NOME_EMPRESA, SITE) | JSON | Excel               ║
║   ✅ Scraping do site + Google Meu Negócio (GMB)                    ║
║   ✅ STATUS_SITE: Ativo / Inativo / Bloqueado / Erro                ║
║   ✅ Separação: Endereço → Cidade, Estado, CEP                      ║
║   ✅ CNPJ, Responsável, Descrição, Nº Avaliações                    ║
║   ✅ Prioridade: GMB > Site                                         ║
║   ✅ Lotes de até 100 empresas com pausa automática                 ║
║   ✅ Exportação XLSX com formatação por categoria                   ║
╚══════════════════════════════════════════════════════════════════════╝
    """)

    print("📋 OPÇÕES:")
    print("1 - Processar lista de empresas (PRODUÇÃO)")
    print("2 - Testar seletores GMB (1 empresa)")

    opcao = input("\nEscolha (1 ou 2): ").strip()

    pasta_saida = input("📁 Pasta para resultados [Enter = 'resultados']: ").strip()
    pasta_saida = pasta_saida if pasta_saida else 'resultados'

    headless_inp = input("🖥️  Modo headless/invisível? (s/n) [padrão: s]: ").strip().lower()
    headless     = headless_inp != 'n'

    scraper = ScraperEnriquecimento(pasta_saida=pasta_saida, headless=headless)

    # ── TESTE DE SELETORES ─────────────────────────
    if opcao == '2':
        nome_teste = input("🔬 Nome da empresa para testar: ").strip()
        if nome_teste:
            scraper.testar_seletores(nome_teste)
        return

    # ── PRODUÇÃO ───────────────────────────────────
    print("\n📂 Formato do arquivo de entrada:")
    print("1 - CSV  (.csv)")
    print("2 - Excel (.xlsx)")
    print("3 - JSON  (.json)")

    fmt = input("\nEscolha o formato (1, 2 ou 3): ").strip()
    caminho = input("Caminho do arquivo: ").strip()

    if fmt == '1':
        empresas = carregar_csv(caminho)
    elif fmt == '2':
        empresas = carregar_excel(caminho)
    elif fmt == '3':
        empresas = carregar_json(caminho)
    else:
        print("❌ Opção inválida!")
        return

    if not empresas:
        print("❌ Erro ao carregar arquivo!")
        return

    delay_inp = input("\n⏱️  Delay entre requisições (s) [padrão: 3]: ").strip()
    delay     = int(delay_inp) if delay_inp.isdigit() else 3

    print(f"\n🚀 Iniciando: {len(empresas)} empresas | delay: {delay}s | headless: {headless}")

    scraper.processar_lista(empresas, delay=delay)
    scraper.visualizar_resultados()

    nome_arq = input("\nNome do arquivo de saída (sem extensão) [Enter = automático]: ").strip()
    nome_arq = nome_arq if nome_arq else None

    resultado_path = scraper.exportar_resultados(nome_arquivo=nome_arq)

    if resultado_path:
        print("\n✅ Processo concluído com sucesso!")
        abrir = input("🔓 Abrir pasta com o arquivo? (s/n): ").strip().lower()
        if abrir == 's':
            import subprocess, platform, os
            pasta = Path(resultado_path).parent
            if platform.system() == 'Windows':
                os.startfile(pasta)
            elif platform.system() == 'Darwin':
                subprocess.run(['open', pasta])
            else:
                subprocess.run(['xdg-open', pasta])

if __name__ == "__main__":
    main()
