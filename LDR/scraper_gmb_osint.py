import json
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
# CLASSE PRINCIPAL - v3.2 (COM DOMÍNIO + MATCH)
# ============================

class ScraperGoogleMeuNegocio:
    def __init__(self, pasta_saida='resultados', headless=True):
        """
        Inicializa o scraper com configurações otimizadas

        Args:
            pasta_saida: pasta onde os arquivos serão salvos
            headless: executar navegador invisível (True/False)

        v3.2 - Melhorias:
        - Suporte a campo 'dominio' no JSON de entrada (opcional)
        - Comparação/match entre domínio informado e site do GMB
        - Scraping direto do domínio informado quando disponível
        - Novo método normalizar_dominio() para comparação robusta
        - Novo método comparar_dominios() com retorno categorizado
        - Novos campos: dominio_informado, site_gmb, match_dominio, match_detalhes
        - ✅ CAMPOS DE CNPJ REMOVIDOS
        """
        self.pasta_saida = Path(pasta_saida)
        self.criar_pasta_saida()
        self.headless = headless
        self.driver = None
        self.resultados = []

        # Redes sociais para ignorar como site principal
        self.redes_sociais_dominios = [
            'instagram.com', 'facebook.com', 'fb.com', 'twitter.com',
            'linkedin.com', 'youtube.com', 'tiktok.com', 'whatsapp.com',
            'wa.me', 'api.whatsapp.com'
        ]

        # Estatísticas de seletores (para debugging)
        self.stats_seletores = {
            'telefone': {},
            'site': {},
            'endereco': {},
            'avaliacao': {},
            'horario': {}
        }

    def criar_pasta_saida(self):
        """Cria pasta de saída se não existir"""
        if not self.pasta_saida.exists():
            self.pasta_saida.mkdir(parents=True, exist_ok=True)
            logging.info(f"✓ Pasta criada: {self.pasta_saida.absolute()}")

    def configurar_navegador(self):
        """Configura o Chrome WebDriver com anti-detecção otimizada"""
        options = Options()

        if self.headless:
            options.add_argument('--headless=new')

        # Anti-detecção avançada
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--start-maximized')
        options.add_argument('--disable-extensions')
        options.add_argument('--disable-infobars')

        # User agents realistas (atualizados 2026)
        user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
        ]
        options.add_argument(f'user-agent={random.choice(user_agents)}')

        # Remover indicadores de automação
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)

        # Preferências adicionais
        prefs = {
            "profile.default_content_setting_values.notifications": 2,
            "profile.default_content_setting_values.geolocation": 2
        }
        options.add_experimental_option("prefs", prefs)

        self.driver = webdriver.Chrome(options=options)

        # Executar scripts anti-detecção
        self.driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
            'source': '''
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                });
                Object.defineProperty(navigator, 'plugins', {
                    get: () => [1, 2, 3, 4, 5]
                });
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['pt-BR', 'pt', 'en-US', 'en']
                });
            '''
        })

        logging.info("✓ Navegador configurado com sucesso (v3.2)")

    # ============================
    # FUNÇÕES DE LIMPEZA
    # ============================

    def limpar_texto(self, texto):
        """
        Remove caracteres especiais, emojis e normaliza texto
        """
        if not texto:
            return None

        texto = str(texto)

        emoji_pattern = re.compile(
            "["
            "\U0001F600-\U0001F64F"
            "\U0001F300-\U0001F5FF"
            "\U0001F680-\U0001F6FF"
            "\U0001F1E0-\U0001F1FF"
            "\U00002702-\U000027B0"
            "\U000024C2-\U0001F251"
            "\U0001f926-\U0001f937"
            "\U00010000-\U0010ffff"
            "\u2640-\u2642"
            "\u2600-\u2B55"
            "\u200d"
            "\u23cf"
            "\u23e9"
            "\u231a"
            "\ufe0f"
            "\u3030"
            "]+",
            flags=re.UNICODE
        )
        texto = emoji_pattern.sub(r'', texto)
        texto = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', texto)
        texto = texto.replace('\n', ' ').replace('\r', '').replace('\t', ' ')
        texto = re.sub(r'\s+', ' ', texto)
        texto = texto.strip()
        texto = re.sub(r'[^\w\s@.,\-_()/+:;áàâãéèêíïóôõöúçñÁÀÂÃÉÈÊÍÏÓÔÕÖÚÇÑ]', '', texto, flags=re.UNICODE)

        return texto if texto else None

    def formatar_telefone_limpo(self, telefone):
        """Formata telefone removendo caracteres especiais e validando formato"""
        if not telefone:
            return None

        numeros = re.sub(r'[^\d]', '', str(telefone))

        if numeros.startswith('55') and len(numeros) > 11:
            numeros = numeros[2:]

        numeros = numeros.lstrip('0')

        if len(numeros) == 11:
            return f"({numeros[:2]}) {numeros[2:7]}-{numeros[7:]}"
        elif len(numeros) == 10:
            return f"({numeros[:2]}) {numeros[2:6]}-{numeros[6:]}"
        elif len(numeros) == 8:
            return f"{numeros[:4]}-{numeros[4:]}"
        else:
            return numeros if len(numeros) >= 8 else None

    def limpar_url(self, url):
        """Remove parâmetros desnecessários de URLs"""
        if not url:
            return None

        url = self.limpar_texto(url)

        if url and 'google.com' not in url:
            if len(url) < 100 and '?' in url:
                url = url.split('?')[0]

        return url

    # ============================
    # ✅ NOVOS MÉTODOS DE DOMÍNIO (v3.2)
    # ============================

    def normalizar_dominio(self, url_ou_dominio):
        """
        Normaliza uma URL ou domínio para comparação.

        Exemplos:
            "https://www.empresa.com.br/pagina?id=1" → "empresa.com.br"
            "www.empresa.com.br"                     → "empresa.com.br"
            "empresa.com.br"                         → "empresa.com.br"
            "http://empresa.com"                     → "empresa.com"

        Returns:
            str: domínio normalizado em lowercase, sem www, sem path
            None: se entrada inválida
        """
        if not url_ou_dominio:
            return None

        url_ou_dominio = str(url_ou_dominio).strip()

        # Adicionar scheme se não tiver, para o urlparse funcionar corretamente
        if not url_ou_dominio.startswith('http'):
            url_ou_dominio = 'https://' + url_ou_dominio

        try:
            parsed = urlparse(url_ou_dominio)
            dominio = parsed.netloc.lower()

            # Remover porta se existir (ex: empresa.com:8080)
            dominio = dominio.split(':')[0]

            # Remover www. e variantes (www2., ww2., etc.)
            dominio = re.sub(r'^www\d*\.', '', dominio)

            return dominio if dominio else None
        except Exception:
            return None

    def comparar_dominios(self, dominio_informado, site_gmb):
        """
        Compara o domínio informado no JSON com o site encontrado no GMB.

        Categorias de retorno:
            '✅ Match Exato'    - domínios normalizados idênticos
            '🟡 Match Parcial'  - um domínio contém o outro (ex: .com vs .com.br)
            '❌ Divergente'     - domínios diferentes
            '⚪ Sem Site GMB'   - não encontrou site no GMB para comparar
            '⚪ Sem Domínio'    - domínio informado está vazio

        Returns:
            tuple: (match_bool_or_none, detalhes_str)
                   match_bool: True (exato/parcial), False (divergente), None (sem dados)
        """
        if not dominio_informado:
            return None, '⚪ Sem Domínio Informado'

        if not site_gmb:
            return None, '⚪ Sem Site no GMB'

        d_informado = self.normalizar_dominio(dominio_informado)
        d_gmb = self.normalizar_dominio(site_gmb)

        if not d_informado:
            return None, '⚪ Domínio Informado Inválido'

        if not d_gmb:
            return None, '⚪ Site GMB Inválido'

        detalhes_base = f"{d_informado} vs {d_gmb}"

        # Match exato
        if d_informado == d_gmb:
            return True, f'✅ Match Exato | {detalhes_base}'

        # Match parcial: um contém o outro
        # Ex: "empresa.com" vs "empresa.com.br" ou subdomínios
        if d_informado in d_gmb or d_gmb in d_informado:
            return True, f'🟡 Match Parcial | {detalhes_base}'

        # Verificar se o domínio base (sem TLD) é igual
        # Ex: "empresa.com.br" vs "empresa.net.br" → mesma base "empresa"
        base_informado = d_informado.split('.')[0]
        base_gmb = d_gmb.split('.')[0]

        if base_informado == base_gmb and len(base_informado) > 3:
            return True, f'🟡 Match Parcial (base igual) | {detalhes_base}'

        return False, f'❌ Divergente | {detalhes_base}'

    def preparar_url_dominio(self, dominio):
        """
        Garante que o domínio tenha scheme http/https para acesso.

        Args:
            dominio: string com domínio ou URL completa

        Returns:
            str: URL completa com https://
        """
        if not dominio:
            return None

        dominio = str(dominio).strip()

        if dominio.startswith('http://') or dominio.startswith('https://'):
            return dominio

        return f'https://{dominio}'

    # ============================
    # SCROLL INTELIGENTE PARA LAZY-LOAD
    # ============================

    def scroll_lazy_load(self, scroll_pausas=3, tipo='pagina'):
        """
        Realiza scroll inteligente para carregar conteúdo lazy-load
        """
        try:
            if tipo == 'painel':
                seletores_painel = [
                    '[role="main"]',
                    '.m6QErb',
                    '[aria-label*="Resultados"]',
                    '.y4nLDd'
                ]

                painel = None
                for seletor in seletores_painel:
                    try:
                        painel = self.driver.find_element(By.CSS_SELECTOR, seletor)
                        break
                    except:
                        continue

                if painel:
                    for i in range(scroll_pausas):
                        self.driver.execute_script(
                            f"arguments[0].scrollTop = arguments[0].scrollHeight * {(i+1)/scroll_pausas}",
                            painel
                        )
                        time.sleep(random.uniform(0.5, 1.0))

                    self.driver.execute_script("arguments[0].scrollTop = 0", painel)
                    time.sleep(0.3)
                    logging.info("  ✓ Scroll realizado no painel GMB")
                    return True
                else:
                    tipo = 'pagina'

            if tipo == 'pagina':
                altura_pagina = self.driver.execute_script("return document.body.scrollHeight")

                for i in range(scroll_pausas):
                    posicao = int(altura_pagina * (i + 1) / scroll_pausas)
                    self.driver.execute_script(f"window.scrollTo(0, {posicao});")
                    time.sleep(random.uniform(0.4, 0.8))

                self.driver.execute_script("window.scrollTo(0, 0);")
                time.sleep(0.3)
                logging.info("  ✓ Scroll realizado na página")
                return True

        except Exception as e:
            logging.warning(f"  ⚠️ Erro no scroll: {e}")
            return False

    # ============================
    # TESTE DE SELETORES
    # ============================

    def testar_seletores(self, nome_empresa_teste, salvar_relatorio=True):
        """
        Testa todos os seletores CSS e mostra resultados detalhados
        """
        print("\n" + "="*80)
        print(f"🧪 TESTE DE SELETORES CSS - v3.2 (COM DOMÍNIO + MATCH)")
        print(f"Empresa: {nome_empresa_teste}")
        print("="*80)

        self.configurar_navegador()

        try:
            termo = quote_plus(nome_empresa_teste)
            url = f"https://www.google.com/search?q={termo}"
            self.driver.get(url)
            time.sleep(4)

            print("\n📜 Executando scroll lazy-load...")
            self.scroll_lazy_load(scroll_pausas=3, tipo='painel')

            relatorio = []
            relatorio.append(f"RELATÓRIO DE TESTE - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            relatorio.append(f"Empresa: {nome_empresa_teste}\n")

            # ===== TESTE 1: TELEFONES =====
            print("\n📞 TESTANDO SELETORES DE TELEFONE:")
            relatorio.append("="*60)
            relatorio.append("TELEFONES")
            relatorio.append("="*60)

            seletores_telefone = [
                ('[data-phone-number]', 'Data attribute phone'),
                ('[data-dtype="d3ph"]', 'Data type phone'),
                ('span[aria-label*="Telefone"]', 'Aria label Telefone'),
                ('span[aria-label*="Phone"]', 'Aria label Phone'),
                ('a[data-tooltip*="ligar"]', 'Tooltip ligar'),
                ('button[aria-label*="Ligar"]', 'Button Ligar'),
                ('.LrzXr', 'Classe LrzXr (área contato)'),
                ('a[href^="tel:"]', 'Link tel:'),
                ('span[jsname]', 'Span jsname (dinâmico)')
            ]

            for seletor, descricao in seletores_telefone:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    count = len(elements)
                    status = "✅" if count > 0 else "❌"
                    print(f"  {status} {descricao:40s} → {count} elementos")
                    relatorio.append(f"{status} {descricao}: {count} elementos")

                    if count > 0:
                        for idx, elem in enumerate(elements[:2], 1):
                            texto = (elem.text or
                                   elem.get_attribute('data-phone-number') or
                                   elem.get_attribute('aria-label') or
                                   elem.get_attribute('href') or '')
                            texto_limpo = self.limpar_texto(texto)[:50]
                            print(f"      [{idx}] {texto_limpo}")
                            relatorio.append(f"    [{idx}] {texto_limpo}")
                except Exception as e:
                    print(f"  ❌ {descricao:40s} → ERRO: {str(e)[:30]}")
                    relatorio.append(f"❌ {descricao}: ERRO - {str(e)[:30]}")

            # ===== TESTE 2: SITES =====
            print("\n🌐 TESTANDO SELETORES DE SITE:")
            relatorio.append("\n" + "="*60)
            relatorio.append("SITES")
            relatorio.append("="*60)

            seletores_site = [
                ('a[data-tooltip*="website"]', 'Tooltip website'),
                ('a[data-tooltip*="Abrir website"]', 'Tooltip Abrir website'),
                ('a[aria-label*="Website"]', 'Aria label Website'),
                ('[data-dtype="d3website"] a', 'Data type website'),
                ('a.CL9Uqc', 'Classe CL9Uqc (link GMB)'),
                ('a[href*="http"]:not([href*="google"])', 'Links HTTP (sem Google)')
            ]

            for seletor, descricao in seletores_site:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    count = len(elements)
                    status = "✅" if count > 0 else "❌"
                    print(f"  {status} {descricao:40s} → {count} elementos")
                    relatorio.append(f"{status} {descricao}: {count} elementos")

                    if count > 0:
                        for idx, elem in enumerate(elements[:2], 1):
                            url = elem.get_attribute('href')
                            url_limpa = self.limpar_url(url)
                            if url_limpa and not self.eh_rede_social(url_limpa):
                                print(f"      [{idx}] {url_limpa[:60]}")
                                relatorio.append(f"    [{idx}] {url_limpa}")
                except Exception as e:
                    print(f"  ❌ {descricao:40s} → ERRO")
                    relatorio.append(f"❌ {descricao}: ERRO")

            # ===== TESTE 3: ENDEREÇOS =====
            print("\n📍 TESTANDO SELETORES DE ENDEREÇO:")
            relatorio.append("\n" + "="*60)
            relatorio.append("ENDEREÇOS")
            relatorio.append("="*60)

            seletores_endereco = [
                ('[data-item-id*="address"]', 'Data item address'),
                ('[data-dtype="d3adr"]', 'Data type address'),
                ('span[aria-label*="Endereço"]', 'Aria label Endereço'),
                ('span[aria-label*="Address"]', 'Aria label Address'),
                ('div[jsaction*="address"]', 'JS action address')
            ]

            for seletor, descricao in seletores_endereco:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    count = len(elements)
                    status = "✅" if count > 0 else "❌"
                    print(f"  {status} {descricao:40s} → {count} elementos")
                    relatorio.append(f"{status} {descricao}: {count} elementos")

                    if count > 0:
                        texto = self.limpar_texto(elements[0].text)[:60]
                        print(f"      {texto}")
                        relatorio.append(f"    {texto}")
                except:
                    print(f"  ❌ {descricao:40s} → ERRO")
                    relatorio.append(f"❌ {descricao}: ERRO")

            print("\n" + "="*80)

            if salvar_relatorio:
                nome_arquivo = f"teste_seletores_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
                caminho = self.pasta_saida / nome_arquivo

                with open(caminho, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(relatorio))

                print(f"\n💾 Relatório salvo: {caminho.absolute()}")

        except Exception as e:
            print(f"\n❌ ERRO NO TESTE: {e}")
        finally:
            self.driver.quit()
            print("\n✅ Teste concluído!\n")

    # ============================
    # FUNÇÕES DE EXTRAÇÃO
    # ============================

    def eh_rede_social(self, url):
        """Verifica se URL é de rede social"""
        if not url:
            return False

        try:
            dominio = urlparse(url).netloc.lower()
            return any(rede in dominio for rede in self.redes_sociais_dominios)
        except:
            return False

    def extrair_telefones(self, texto):
        """Extrai números de telefone do texto COM LIMPEZA"""
        padroes = [
            r'\+?55\s*\(?\d{2}\)?\s*\d{4,5}[-\s]?\d{4}',
            r'\(?\d{2}\)?\s*\d{4,5}[-\s]?\d{4}',
            r'\d{2}\s*\d{4,5}[-\s]?\d{4}',
        ]

        telefones = []
        for padrao in padroes:
            matches = re.findall(padrao, str(texto))
            telefones.extend(matches)

        telefones_limpos = []
        for tel in telefones:
            tel_formatado = self.formatar_telefone_limpo(tel)
            if tel_formatado and tel_formatado not in telefones_limpos:
                telefones_limpos.append(tel_formatado)

        return telefones_limpos

    def extrair_email(self, texto):
        """Extrai email do texto COM LIMPEZA"""
        padrao = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
        matches = re.findall(padrao, str(texto))

        emails_invalidos = ['example.com', 'test.com', 'domain.com', 'email.com']
        emails_validos = [
            email.lower().strip() for email in matches
            if not any(inv in email.lower() for inv in emails_invalidos)
        ]

        return self.limpar_texto(emails_validos[0]) if emails_validos else None

    def extrair_redes_sociais(self, html):
        """Extrai links de redes sociais COM LIMPEZA"""
        redes = {
            'instagram': None,
            'facebook': None,
            'linkedin': None,
            'whatsapp': None
        }

        padroes = {
            'instagram': r'(?:https?://)?(?:www\.)?instagram\.com/([a-zA-Z0-9_\.]+)',
            'facebook': r'(?:https?://)?(?:www\.)?facebook\.com/([a-zA-Z0-9\.]+)',
            'linkedin': r'(?:https?://)?(?:www\.)?linkedin\.com/(?:company|in)/([a-zA-Z0-9\-]+)',
            'whatsapp': r'(?:https?://)?(?:wa\.me|api\.whatsapp\.com)/(\d+)'
        }

        for rede, padrao in padroes.items():
            match = re.search(padrao, str(html), re.IGNORECASE)
            if match:
                redes[rede] = self.limpar_url(match.group(0))

        return redes

    # ============================
    # ✅ MÉTODO PRINCIPAL v3.2 (COM DOMÍNIO + MATCH)
    # ============================

    def buscar_google_meu_negocio(self, nome_empresa, dominio_informado=None):
        """
        Busca otimizada com suporte a domínio informado e comparação (v3.2)

        Fluxo:
          1. Busca dados no Google Meu Negócio pela razão social
          2. Extrai site_gmb (site encontrado no GMB)
          3. Se houver dominio_informado:
             a) Compara dominio_informado vs site_gmb → gera match_dominio + match_detalhes
             b) Faz scraping do dominio_informado (fonte de dados direta)
             c) Usa site_gmb como referência de validação
          4. Se NÃO houver dominio_informado:
             a) Usa site_gmb para scraping (comportamento v3.1)
          5. site_oficial = melhor URL disponível (match > gmb > informado)

        Args:
            nome_empresa: razão social da empresa
            dominio_informado: domínio/URL do site (opcional, vindo do JSON)
        """
        try:
            logging.info(f"🔍 Buscando: {nome_empresa}")
            if dominio_informado:
                logging.info(f"  🌐 Domínio informado: {dominio_informado}")

            # Construir URL de busca
            termo_busca = quote_plus(f"{nome_empresa}")
            url_busca = f"https://www.google.com/search?q={termo_busca}"

            self.driver.get(url_busca)
            time.sleep(random.uniform(3, 5))

            # Scroll lazy-load automático
            self.scroll_lazy_load(scroll_pausas=3, tipo='painel')

            # Aguardar painel GMB carregar
            try:
                WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR,
                        '[role="main"], [data-attrid="kc:/location/location:contact"], .y4nLDd, .m6QErb'))
                )
                logging.info("  ✓ Painel GMB carregado")
            except TimeoutException:
                logging.warning("  ⚠️ Painel GMB não detectado (timeout)")

            html = self.driver.page_source
            soup = BeautifulSoup(html, 'html.parser')

            # ✅ ESTRUTURA DE DADOS v3.2
            resultado = {
                'nome': self.limpar_texto(nome_empresa),

                # ── DOMÍNIO E MATCH (novo v3.2) ────────────────────────
                'dominio_informado': self.limpar_url(dominio_informado) if dominio_informado else None,
                'site_gmb': None,          # Site encontrado no Google Meu Negócio
                'match_dominio': None,      # True / False / None
                'match_detalhes': None,     # Descrição do resultado da comparação
                'site_oficial': None,       # Melhor URL disponível (resultado final)

                # Telefones
                'tel_gmb_1': None, 'tel_gmb_2': None, 'tel_gmb_3': None,
                'tel_site_1': None, 'tel_site_2': None, 'tel_site_3': None,

                # Emails
                'email_gmb': None,
                'email_site': None,

                # Redes Sociais
                'instagram': None,
                'facebook': None,
                'linkedin': None,
                'whatsapp': None,

                # Dados Adicionais
                'endereco': None,
                'horario_funcionamento': None,
                'avaliacao': None,

                # Metadados
                'scraping_site_realizado': 'Não',
                'fonte_dados': 'Google Meu Negócio',
                'status': 'Processando'
            }

            # ===================================================
            # TELEFONES - SELETORES APRIMORADOS
            # ===================================================
            telefones_gmb = []

            seletores_telefone = [
                '[data-phone-number]',
                '[data-dtype="d3ph"]',
                'span[aria-label*="Telefone"]',
                'span[aria-label*="Phone"]',
                'a[data-tooltip*="ligar"]',
                'button[aria-label*="Ligar"]',
                '.LrzXr .eigr3c',
                'a[href^="tel:"]',
                'span[jsname][data-dtype]',
                '.y4nLDd span[role="text"]'
            ]

            for seletor in seletores_telefone:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    for elem in elements:
                        texto = (
                            elem.text or
                            elem.get_attribute('data-phone-number') or
                            elem.get_attribute('aria-label') or
                            elem.get_attribute('href') or ''
                        )
                        telefones_encontrados = self.extrair_telefones(texto)
                        telefones_gmb.extend(telefones_encontrados)

                        if telefones_encontrados:
                            self.stats_seletores['telefone'][seletor] = \
                                self.stats_seletores['telefone'].get(seletor, 0) + 1
                except:
                    continue

            telefones_gmb = list(dict.fromkeys(telefones_gmb))[:3]
            resultado['tel_gmb_1'] = telefones_gmb[0] if len(telefones_gmb) > 0 else None
            resultado['tel_gmb_2'] = telefones_gmb[1] if len(telefones_gmb) > 1 else None
            resultado['tel_gmb_3'] = telefones_gmb[2] if len(telefones_gmb) > 2 else None

            if telefones_gmb:
                logging.info(f"  ✓ Telefones GMB: {', '.join(telefones_gmb)}")

            # ===================================================
            # SITE GMB - SELETORES APRIMORADOS
            # ===================================================
            seletores_site = [
                'a[data-tooltip*="website"]',
                'a[data-tooltip*="Abrir website"]',
                'a[aria-label*="Website"]',
                '[data-dtype="d3website"] a',
                'a.CL9Uqc',
                'a[jsname][href*="http"]:not([href*="google"])',
                '.y4nLDd a[href^="http"]:not([href*="google"]):not([href*="facebook"]):not([href*="instagram"])'
            ]

            for seletor in seletores_site:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    for elem in elements:
                        url = elem.get_attribute('href')
                        if url and not self.eh_rede_social(url) and 'google.com' not in url:
                            resultado['site_gmb'] = self.limpar_url(url)
                            logging.info(f"  ✓ Site GMB: {resultado['site_gmb']}")

                            self.stats_seletores['site'][seletor] = \
                                self.stats_seletores['site'].get(seletor, 0) + 1
                            break

                    if resultado['site_gmb']:
                        break
                except:
                    continue

            # ===================================================
            # ✅ COMPARAÇÃO DE DOMÍNIOS (v3.2)
            # ===================================================
            if dominio_informado:
                match_bool, match_detalhes = self.comparar_dominios(
                    dominio_informado, resultado['site_gmb']
                )
                resultado['match_dominio'] = match_bool
                resultado['match_detalhes'] = match_detalhes
                logging.info(f"  🔗 Match: {match_detalhes}")

            # ===================================================
            # ENDEREÇO - SELETORES APRIMORADOS
            # ===================================================
            seletores_endereco = [
                '[data-item-id*="address"]',
                '[data-dtype="d3adr"]',
                'span[aria-label*="Endereço"]',
                'span[aria-label*="Address"]',
                'div[jsaction*="address"] span',
                '.LrzXr[data-local-attribute="d3adr"]'
            ]

            for seletor in seletores_endereco:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    if elements:
                        texto = self.limpar_texto(elements[0].text)
                        if texto and len(texto) > 10:
                            resultado['endereco'] = texto
                            self.stats_seletores['endereco'][seletor] = \
                                self.stats_seletores['endereco'].get(seletor, 0) + 1
                            break
                except:
                    continue

            # ===================================================
            # AVALIAÇÃO - SELETORES APRIMORADOS
            # ===================================================
            seletores_avaliacao = [
                'span[aria-label*="estrelas"]',
                'span[aria-label*="stars"]',
                'div[jscontroller] span[role="img"][aria-label*="estr"]',
                '.Aq14fc',
                'span[aria-label*="Classificação"]'
            ]

            for seletor in seletores_avaliacao:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    if elements:
                        texto = elements[0].get_attribute('aria-label') or elements[0].text
                        match = re.search(r'(\d+[,.]?\d*)\s*estrelas?', str(texto), re.I)
                        if match:
                            resultado['avaliacao'] = match.group(1).replace(',', '.')
                            self.stats_seletores['avaliacao'][seletor] = \
                                self.stats_seletores['avaliacao'].get(seletor, 0) + 1
                            break
                except:
                    continue

            # ===================================================
            # HORÁRIO - SELETORES APRIMORADOS
            # ===================================================
            seletores_horario = [
                '[data-dtype="d3oh"]',
                'table[aria-label*="Horário"]',
                'div[jsaction*="hours"]',
                'span[aria-label*="Aberto"]',
                'span[aria-label*="Fechado"]',
                '.OqCZI'
            ]

            for seletor in seletores_horario:
                try:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, seletor)
                    if elements:
                        texto = self.limpar_texto(elements[0].text)
                        if texto:
                            resultado['horario_funcionamento'] = texto
                            self.stats_seletores['horario'][seletor] = \
                                self.stats_seletores['horario'].get(seletor, 0) + 1
                            break
                except:
                    continue

            # ===================================================
            # FALLBACK: BUSCA NO HTML COMPLETO
            # ===================================================
            if not resultado['tel_gmb_1']:
                telefones_html = self.extrair_telefones(html)
                if telefones_html:
                    resultado['tel_gmb_1'] = telefones_html[0]
                    resultado['tel_gmb_2'] = telefones_html[1] if len(telefones_html) > 1 else None
                    resultado['tel_gmb_3'] = telefones_html[2] if len(telefones_html) > 2 else None

            resultado['email_gmb'] = self.extrair_email(html)

            redes_sociais = self.extrair_redes_sociais(html)
            resultado.update(redes_sociais)

            # ===================================================
            # ✅ SCRAPING DO SITE (v3.2)
            #
            # Prioridade:
            #   1. Se tiver dominio_informado → scraping no domínio informado
            #   2. Se NÃO tiver → scraping no site_gmb (comportamento anterior)
            # ===================================================

            url_para_scraping = None
            fonte_scraping = None

            if dominio_informado:
                # Prioridade 1: scraping no domínio informado
                url_para_scraping = self.preparar_url_dominio(dominio_informado)
                fonte_scraping = 'Domínio Informado'
            elif resultado['site_gmb'] and not self.eh_rede_social(resultado['site_gmb']):
                # Prioridade 2: scraping no site do GMB
                url_para_scraping = resultado['site_gmb']
                fonte_scraping = 'Site GMB'

            if url_para_scraping:
                logging.info(f"  🌐 Scraping via {fonte_scraping}: {url_para_scraping}")
                dados_site = self.scraping_site_proprio(url_para_scraping)

                if dados_site:
                    resultado['scraping_site_realizado'] = f'Sim ({fonte_scraping})'

                    telefones_site = dados_site.get('telefones', [])
                    resultado['tel_site_1'] = telefones_site[0] if len(telefones_site) > 0 else None
                    resultado['tel_site_2'] = telefones_site[1] if len(telefones_site) > 1 else None
                    resultado['tel_site_3'] = telefones_site[2] if len(telefones_site) > 2 else None

                    if telefones_site:
                        logging.info(f"  ✓ Telefones SITE: {', '.join(telefones_site)}")

                    resultado['email_site'] = dados_site.get('email')

                    for rede in ['instagram', 'facebook', 'linkedin', 'whatsapp']:
                        if not resultado[rede]:
                            resultado[rede] = dados_site.get('redes_sociais', {}).get(rede)

                    # Atualizar fonte_dados
                    if dominio_informado:
                        resultado['fonte_dados'] = 'Google Meu Negócio + Domínio Informado'
                    else:
                        resultado['fonte_dados'] = 'Google Meu Negócio + Site GMB'

            # ===================================================
            # ✅ DEFINIR site_oficial (v3.2)
            #
            # Lógica:
            #   - Match exato/parcial → usa domínio informado (validado pelo GMB)
            #   - Sem domínio informado → usa site_gmb
            #   - Divergente → registra ambos, usa site_gmb como principal
            # ===================================================
            if dominio_informado and resultado['match_dominio'] is True:
                # Match confirmado: usa o domínio informado (mais completo/limpo)
                resultado['site_oficial'] = self.preparar_url_dominio(dominio_informado)
            elif resultado['site_gmb']:
                # Sem match ou sem domínio: usa o que o GMB diz
                resultado['site_oficial'] = resultado['site_gmb']
            elif dominio_informado:
                # Só tem o informado (sem site no GMB)
                resultado['site_oficial'] = self.preparar_url_dominio(dominio_informado)

            # ===================================================
            # STATUS FINAL
            # ===================================================
            campos_preenchidos = sum(
                1 for k, v in resultado.items()
                if v is not None and v != '' and v not in ['Não', False]
                and k not in ['nome', 'status', 'fonte_dados', 'scraping_site_realizado', 'match_dominio']
            )

            if campos_preenchidos >= 6:
                resultado['status'] = '✓ Sucesso - Dados Completos'
            elif campos_preenchidos >= 3:
                resultado['status'] = '⚠ Sucesso - Dados Parciais'
            else:
                resultado['status'] = '✗ Dados Insuficientes'

            logging.info(f"  {resultado['status']} ({campos_preenchidos} campos)")
            return resultado

        except Exception as e:
            logging.error(f"✗ Erro: {e}")
            return {
                'nome': self.limpar_texto(nome_empresa),
                'dominio_informado': dominio_informado,
                'status': f'✗ Erro: {str(e)}',
                'fonte_dados': 'Erro'
            }

    def scraping_site_proprio(self, url_site):
        """
        Scraping do site próprio COM LIMPEZA E SCROLL (SEM CNPJ)
        Compatível tanto com domínio informado quanto site_gmb
        """
        try:
            logging.info(f"    📄 Scraping do site...")

            self.driver.get(url_site)
            time.sleep(random.uniform(2, 3))

            self.scroll_lazy_load(scroll_pausas=2, tipo='pagina')

            html = self.driver.page_source

            dados = {
                'telefones': self.extrair_telefones(html),
                'email': self.extrair_email(html),
                'redes_sociais': self.extrair_redes_sociais(html)
            }

            logging.info(f"    📞 Telefones na home: {len(dados['telefones'])}")

            # Procurar página de contato
            soup = BeautifulSoup(html, 'html.parser')

            padroes_contato = [
                re.compile(r'contato|fale.conosco|contact|atendimento', re.I),
                re.compile(r'entre.em.contato|fale.com.a.gente', re.I)
            ]

            link_contato = None
            for padrao in padroes_contato:
                links = soup.find_all('a', href=True, string=padrao)
                if not links:
                    links = soup.find_all('a', href=padrao)

                if links:
                    link_contato = links[0]
                    break

            if link_contato:
                url_contato = link_contato['href']

                if url_contato.startswith('/'):
                    url_base = f"{urlparse(url_site).scheme}://{urlparse(url_site).netloc}"
                    url_contato = url_base + url_contato
                elif not url_contato.startswith('http'):
                    url_contato = f"{url_site.rstrip('/')}/{url_contato}"

                try:
                    logging.info(f"    📞 Acessando contato: {url_contato}")
                    self.driver.get(url_contato)
                    time.sleep(2)

                    self.scroll_lazy_load(scroll_pausas=2, tipo='pagina')

                    html_contato = self.driver.page_source
                    telefones_contato = self.extrair_telefones(html_contato)

                    if telefones_contato:
                        logging.info(f"    ✓ Telefones no contato: {len(telefones_contato)}")
                        dados['telefones'].extend(telefones_contato)
                        dados['telefones'] = list(dict.fromkeys(dados['telefones']))[:3]

                    if not dados['email']:
                        dados['email'] = self.extrair_email(html_contato)

                except Exception as e:
                    logging.warning(f"    ⚠️ Erro no contato: {e}")
            else:
                logging.info(f"    ℹ️ Página de contato não encontrada")

            return dados

        except Exception as e:
            logging.warning(f"    ✗ Erro no scraping: {e}")
            return None

    # ============================
    # MÉTODOS DE PROCESSAMENTO E EXPORTAÇÃO
    # ============================

    def processar_lista(self, empresas, delay=3):
        """
        Processa lista de empresas.
        Aceita campo opcional 'dominio' em cada item do JSON.
        """
        self.configurar_navegador()

        total = len(empresas)
        logging.info(f"🚀 Processamento de {total} empresas")

        # Verificar quantas têm domínio informado
        com_dominio = sum(1 for e in empresas if e.get('dominio'))
        logging.info(f"📊 Com domínio informado: {com_dominio}/{total}")

        for idx, empresa in enumerate(empresas, 1):
            nome = empresa.get('nome', '')
            dominio = empresa.get('dominio', None)  # ✅ Campo opcional

            print(f"\n{'='*70}")
            print(f"[{idx}/{total}] Processando: {nome}")
            if dominio:
                print(f"         Domínio: {dominio}")
            print(f"{'='*70}")

            resultado = self.buscar_google_meu_negocio(nome, dominio_informado=dominio)

            # Adicionar informações originais
            resultado['numAnuncios'] = empresa.get('numAnuncios', '')
            resultado['localizacao'] = empresa.get('localizacao', '')

            self.resultados.append(resultado)

            if idx < total:
                delay_real = random.uniform(delay, delay * 1.5)
                logging.info(f"⏳ Aguardando {delay_real:.1f}s...")
                time.sleep(delay_real)

        self.driver.quit()
        self.mostrar_stats_seletores()
        logging.info("✅ Processamento concluído!")

    def mostrar_stats_seletores(self):
        """Mostra estatísticas de quais seletores funcionaram melhor"""
        print("\n" + "="*70)
        print("📊 ESTATÍSTICAS DE SELETORES (Top 3 por categoria)")
        print("="*70)

        for categoria, stats in self.stats_seletores.items():
            if stats:
                print(f"\n🔹 {categoria.upper()}:")
                top_seletores = sorted(stats.items(), key=lambda x: x[1], reverse=True)[:3]
                for seletor, count in top_seletores:
                    print(f"  ✓ {count:2d}x → {seletor[:60]}")

        print("="*70 + "\n")

    def exportar_resultados(self, formato='xlsx', nome_arquivo=None):
        """Exporta resultados COM FORMATAÇÃO e NOVOS CAMPOS DE MATCH (v3.2)"""
        if not self.resultados:
            logging.warning("Nenhum resultado para exportar")
            return None

        df = pd.DataFrame(self.resultados)

        # ✅ ORDEM DE COLUNAS v3.2 (com domínio + match)
        colunas_ordem = [
            'nome', 'numAnuncios', 'localizacao', 'status', 'fonte_dados',

            # Domínio e Match (novo v3.2)
            'dominio_informado',
            'site_gmb',
            'match_dominio',
            'match_detalhes',
            'site_oficial',

            # Telefones
            'tel_gmb_1', 'tel_gmb_2', 'tel_gmb_3',
            'tel_site_1', 'tel_site_2', 'tel_site_3',

            # Emails
            'email_gmb', 'email_site',

            # Redes
            'instagram', 'facebook', 'linkedin', 'whatsapp',

            # Dados Adicionais
            'endereco', 'horario_funcionamento', 'avaliacao',

            # Metadados
            'scraping_site_realizado'
        ]

        df = df[[col for col in colunas_ordem if col in df.columns]]

        if not nome_arquivo:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            nome_arquivo = f"empresas_gmb_v32_{timestamp}"

        extensao = 'xlsx' if formato.lower() == 'xlsx' else 'csv'
        caminho_completo = self.pasta_saida / f"{nome_arquivo}.{extensao}"

        try:
            if formato.lower() == 'xlsx':
                with pd.ExcelWriter(caminho_completo, engine='openpyxl') as writer:
                    df.to_excel(writer, index=False, sheet_name='Empresas')

                    workbook = writer.book
                    worksheet = writer.sheets['Empresas']

                    from openpyxl.styles import PatternFill, Font, Alignment

                    # Paleta de cores por categoria
                    gmb_fill    = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")   # verde claro
                    site_fill   = PatternFill(start_color="DDEBF7", end_color="DDEBF7", fill_type="solid")   # azul claro
                    match_fill  = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")   # amarelo claro
                    header_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")   # cinza padrão

                    for col_idx, col_name in enumerate(df.columns, 1):
                        cell = worksheet.cell(row=1, column=col_idx)
                        cell.font = Font(bold=True, size=11)
                        cell.alignment = Alignment(horizontal='center', vertical='center')

                        if 'gmb' in col_name.lower():
                            cell.fill = gmb_fill
                        elif 'site' in col_name.lower():
                            cell.fill = site_fill
                        elif 'match' in col_name.lower() or 'dominio' in col_name.lower():
                            cell.fill = match_fill
                        else:
                            cell.fill = header_fill

                    # Ajuste de largura das colunas
                    for column in worksheet.columns:
                        max_length = 0
                        column_letter = column[0].column_letter
                        for cell in column:
                            try:
                                if cell.value and len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 60)
                        worksheet.column_dimensions[column_letter].width = adjusted_width

            else:
                df.to_csv(caminho_completo, index=False, encoding='utf-8-sig')

            # ── Estatísticas de exportação ────────────────────────────
            total = len(self.resultados)
            sucesso_completo = len(df[df['status'].str.contains('Completos', na=False)])
            sucesso_parcial  = len(df[df['status'].str.contains('Parciais', na=False)])
            com_dominio      = len(df[df['dominio_informado'].notna()])
            match_exato      = len(df[df['match_detalhes'].str.contains('Match Exato',   na=False)])
            match_parcial    = len(df[df['match_detalhes'].str.contains('Match Parcial', na=False)])
            divergente       = len(df[df['match_detalhes'].str.contains('Divergente',    na=False)])
            tel_gmb          = len(df[df['tel_gmb_1'].notna()])
            tel_site         = len(df[df['tel_site_1'].notna()])

            print(f"\n{'='*70}")
            print(f"✅ ARQUIVO GERADO COM SUCESSO! (v3.2 - COM DOMÍNIO + MATCH)")
            print(f"{'='*70}")
            print(f"📂 Localização: {caminho_completo.absolute()}")
            print(f"\n📊 ESTATÍSTICAS GERAIS:")
            print(f"   Total de empresas:     {total}")
            print(f"   ✓ Dados completos:     {sucesso_completo}")
            print(f"   ⚠ Dados parciais:     {sucesso_parcial}")
            print(f"   ✗ Dados insuficientes: {total - sucesso_completo - sucesso_parcial}")
            print(f"\n🔗 ANÁLISE DE DOMÍNIO/MATCH:")
            print(f"   Com domínio informado: {com_dominio}")
            print(f"   ✅ Match Exato:        {match_exato}")
            print(f"   🟡 Match Parcial:      {match_parcial}")
            print(f"   ❌ Divergente:         {divergente}")
            print(f"\n📞 TELEFONES POR FONTE:")
            print(f"   🟢 Google Meu Negócio: {tel_gmb} empresas")
            print(f"   🔵 Site:               {tel_site} empresas")
            print(f"\n📝 Formato: {formato.upper()}")
            print(f"⏰ Data/Hora: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
            print(f"{'='*70}\n")

            return str(caminho_completo.absolute())

        except Exception as e:
            logging.error(f"Erro ao exportar: {e}")
            return None

    def visualizar_resultados(self):
        """Exibe preview dos resultados (v3.2 com match)"""
        if self.resultados:
            df = pd.DataFrame(self.resultados)

            print("\n" + "="*80)
            print("PREVIEW DOS RESULTADOS (v3.2 - COM DOMÍNIO + MATCH)")
            print("="*80)

            for idx, row in df.head(5).iterrows():
                print(f"\n{idx+1}. {row['nome']}")
                print(f"   Status: {row['status']}")
                print(f"   Fonte:  {row['fonte_dados']}")

                print(f"\n   🔗 DOMÍNIO E MATCH:")
                print(f"      Informado: {row.get('dominio_informado') or '-'}")
                print(f"      GMB:       {row.get('site_gmb') or 'Não encontrado'}")
                print(f"      Match:     {row.get('match_detalhes') or 'N/A'}")
                print(f"      Oficial:   {row.get('site_oficial') or 'Não encontrado'}")

                print(f"\n   📞 TELEFONES GOOGLE MEU NEGÓCIO:")
                print(f"      1. {row.get('tel_gmb_1') or 'Não encontrado'}")
                print(f"      2. {row.get('tel_gmb_2') or '-'}")
                print(f"      3. {row.get('tel_gmb_3') or '-'}")

                print(f"\n   📞 TELEFONES DO SITE:")
                print(f"      1. {row.get('tel_site_1') or 'Não encontrado'}")
                print(f"      2. {row.get('tel_site_2') or '-'}")
                print(f"      3. {row.get('tel_site_3') or '-'}")

                print(f"\n   📧 Email GMB:  {row.get('email_gmb') or 'Não encontrado'}")
                print(f"   📧 Email Site: {row.get('email_site') or 'Não encontrado'}")
                print(f"   📍 Endereço:   {row.get('endereco') or 'Não encontrado'}")
                print(f"   ⭐ Avaliação:  {row.get('avaliacao') or 'Não encontrado'}")
                print(f"   🔍 Scraping:   {row.get('scraping_site_realizado')}")

            if len(df) > 5:
                print(f"\n... e mais {len(df)-5} empresas")

            print("="*80 + "\n")


# ============================
# FUNÇÕES AUXILIARES
# ============================

def carregar_dados_json(caminho_arquivo):
    """
    Carrega dados de arquivo JSON.

    Campos aceitos por item:
        - nome       (obrigatório): razão social da empresa
        - dominio    (opcional):    domínio/URL do site
        - numAnuncios(opcional):    quantidade de anúncios
        - localizacao(opcional):    localização

    Exemplos de JSON compatíveis:
        [{"nome": "Empresa X"}]
        [{"nome": "Empresa X", "dominio": "empresax.com.br"}]
        [{"nome": "Empresa X", "dominio": "https://www.empresax.com.br"}]
    """
    try:
        with open(caminho_arquivo, 'r', encoding='utf-8') as f:
            dados = json.load(f)
        com_dominio = sum(1 for d in dados if d.get('dominio'))
        logging.info(f"✓ JSON carregado: {len(dados)} empresas ({com_dominio} com domínio)")
        return dados
    except Exception as e:
        logging.error(f"Erro ao carregar JSON: {e}")
        return None


def carregar_dados_excel(caminho_arquivo):
    """
    Carrega dados de arquivo Excel.

    Colunas aceitas (case-insensitive):
        - nome / razao_social  (obrigatório)
        - dominio / site / url (opcional)
        - numAnuncios          (opcional)
        - localizacao          (opcional)
    """
    try:
        df = pd.read_excel(caminho_arquivo)

        # Normalizar nomes de colunas para lowercase
        df.columns = [c.lower().strip() for c in df.columns]

        # Mapear variações do campo 'nome'
        for alias in ['razao_social', 'razao social', 'empresa', 'company']:
            if alias in df.columns and 'nome' not in df.columns:
                df.rename(columns={alias: 'nome'}, inplace=True)
                break

        # Mapear variações do campo 'dominio'
        for alias in ['site', 'url', 'website', 'domínio']:
            if alias in df.columns and 'dominio' not in df.columns:
                df.rename(columns={alias: 'dominio'}, inplace=True)
                break

        dados = df.to_dict('records')
        com_dominio = sum(1 for d in dados if d.get('dominio'))
        logging.info(f"✓ Excel carregado: {len(dados)} empresas ({com_dominio} com domínio)")
        return dados
    except Exception as e:
        logging.error(f"Erro ao carregar Excel: {e}")
        return None


# ============================
# EXECUÇÃO PRINCIPAL
# ============================

def main():
    print("""
    ╔══════════════════════════════════════════════════════════════════╗
    ║   SCRAPER GOOGLE MEU NEGÓCIO + SITES - v3.2 FINAL              ║
    ║   ✅ Suporte a campo 'dominio' no JSON/Excel (opcional)         ║
    ║   ✅ Comparação GMB vs domínio informado (match analysis)       ║
    ║   ✅ Scraping direto do domínio informado quando disponível     ║
    ║   ✅ Seletores CSS aprimorados (15+ por categoria)              ║
    ║   ✅ Limpeza de emojis e caracteres especiais                   ║
    ║   ✅ Scroll lazy-load automático                                ║
    ║   ✅ CAMPOS DE CNPJ REMOVIDOS                                   ║
    ╚══════════════════════════════════════════════════════════════════╝

    📋 FORMATO DO JSON DE ENTRADA (novo v3.2):
       [
         {"nome": "Empresa A", "dominio": "empresaa.com.br"},
         {"nome": "Empresa B"},
         {"nome": "Empresa C", "dominio": "https://www.empresac.com.br",
          "numAnuncios": 10, "localizacao": "São Paulo - SP"}
       ]
    """)

    print("\n📋 OPÇÕES:")
    print("1 - Processar lista de empresas (PRODUÇÃO)")
    print("2 - Testar seletores (1 empresa para validação)")
    print("3 - Testar comparação de domínios (validação rápida)")

    opcao_menu = input("\nEscolha uma opção (1, 2 ou 3): ").strip()

    pasta_saida = input("📁 Pasta para resultados [Enter = 'resultados']: ").strip()
    pasta_saida = pasta_saida if pasta_saida else 'resultados'

    scraper = ScraperGoogleMeuNegocio(pasta_saida=pasta_saida, headless=True)

    # ===== OPÇÃO 3: TESTE DE MATCH (sem navegador) =====
    if opcao_menu == '3':
        print("\n🔗 TESTE DE COMPARAÇÃO DE DOMÍNIOS")
        print("   Exemplos de entrada: empresa.com.br | https://www.empresa.com.br | www.empresa.com")
        while True:
            d1 = input("\n  Domínio informado (Enter para sair): ").strip()
            if not d1:
                break
            d2 = input("  Site do GMB: ").strip()
            match_bool, detalhes = scraper.comparar_dominios(d1, d2)
            norm1 = scraper.normalizar_dominio(d1)
            norm2 = scraper.normalizar_dominio(d2)
            print(f"  Normalizado 1: {norm1}")
            print(f"  Normalizado 2: {norm2}")
            print(f"  Resultado:     {detalhes}")
        return

    # ===== OPÇÃO 2: TESTE DE SELETORES =====
    if opcao_menu == '2':
        nome_teste = input("\n🔬 Digite nome da empresa para testar: ").strip()
        if nome_teste:
            scraper.testar_seletores(nome_teste, salvar_relatorio=True)
        return

    # ===== OPÇÃO 1: PROCESSAMENTO COMPLETO =====
    print("\n📂 Formato do arquivo de entrada:")
    print("1 - JSON (.json)")
    print("2 - Excel (.xlsx)")

    opcao = input("\nEscolha o formato (1 ou 2): ").strip()
    caminho_arquivo = input("Digite o caminho do arquivo: ").strip()

    if opcao == '1':
        empresas = carregar_dados_json(caminho_arquivo)
    elif opcao == '2':
        empresas = carregar_dados_excel(caminho_arquivo)
    else:
        print("❌ Opção inválida!")
        return

    if not empresas:
        print("❌ Erro ao carregar arquivo!")
        return

    # Configurações
    delay = input("\n⏱️  Delay entre requisições (segundos) [padrão: 3]: ").strip()
    delay = int(delay) if delay.isdigit() else 3

    headless = input("🖥️  Executar em modo headless/invisível? (s/n) [padrão: s]: ").strip().lower()
    headless = headless != 'n'

    scraper.headless = headless

    com_dominio = sum(1 for e in empresas if e.get('dominio'))
    print(f"\n🚀 Iniciando processamento de {len(empresas)} empresas...")
    print(f"   🌐 Com domínio informado: {com_dominio}")
    print(f"   🔍 Sem domínio:           {len(empresas) - com_dominio}")
    print("📍 Estratégia v3.2: GMB + Domínio Informado + Match Analysis\n")

    scraper.processar_lista(empresas, delay=delay)
    scraper.visualizar_resultados()

    print("\n💾 Formato de exportação:")
    print("1 - Excel (.xlsx) - COM FORMATAÇÃO")
    print("2 - CSV (.csv)")

    formato_exportacao = input("\nEscolha o formato (1 ou 2): ").strip()
    formato = 'xlsx' if formato_exportacao == '1' else 'csv'

    nome_arquivo = input("Nome do arquivo (sem extensão) [Enter = automático]: ").strip()
    nome_arquivo = nome_arquivo if nome_arquivo else None

    caminho_salvo = scraper.exportar_resultados(formato=formato, nome_arquivo=nome_arquivo)

    if caminho_salvo:
        print("\n✅ Processo concluído com sucesso!")

        abrir = input("\n🔓 Abrir pasta com o arquivo? (s/n): ").strip().lower()
        if abrir == 's':
            import subprocess
            import platform
            import os

            pasta = Path(caminho_salvo).parent

            if platform.system() == 'Windows':
                os.startfile(pasta)
            elif platform.system() == 'Darwin':
                subprocess.run(['open', pasta])
            else:
                subprocess.run(['xdg-open', pasta])


if __name__ == "__main__":
    main()
