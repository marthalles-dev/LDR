"""
PROCESSADOR CNPJ - ADAPTADO PARA ESTRUTURA REAL
Versão: 3.1 - Compatível com arquivos processados e brutos
"""

import os
import duckdb
import pandas as pd
from pathlib import Path
from datetime import datetime
from tqdm import tqdm

class ProcessadorCNPJ_Adaptado:
    """Processador que aceita arquivos processados ou brutos"""
    
    def __init__(self, caminho_base):
        """
        Args:
            caminho_base (str): Pasta base (ex: D:/CNPJ_BR/Agosto-25)
        """
        self.caminho_base = Path(caminho_base)
        
        # Pasta de saída
        self.pasta_saida = Path.home() / "Documents" / "CNPJ_BigData"
        self.pasta_saida.mkdir(parents=True, exist_ok=True)
        
        # Banco DuckDB
        self.db_path = self.pasta_saida / "cnpj_brasil.duckdb"
        self.conn = duckdb.connect(str(self.db_path))
        
        # Configurar DuckDB
        self.conn.execute("SET threads TO 8")
        self.conn.execute("SET memory_limit='8GB'")
        
        print(f"✅ Banco DuckDB: {self.db_path}")
        print(f"📁 Pasta base: {self.caminho_base}")
    
    def mapear_arquivos(self):
        """Mapeia todos os arquivos disponíveis (processados + brutos)"""
        
        print("\n" + "="*70)
        print("🗺️  MAPEANDO ARQUIVOS")
        print("="*70)
        
        self.arquivos_mapeados = {
            'processados': {
                'empresas': [],
                'estabelecimentos': [],
                'socios': [],
                'cnaes': [],
                'municipios': []
            },
            'brutos': {
                'empresas': [],
                'estabelecimentos': [],
                'socios': [],
                'cnaes': [],
                'municipios': [],
                'naturezas': [],
                'qualificacoes': [],
                'paises': [],
                'motivos': []
            }
        }
        
        # Buscar recursivamente
        for root, dirs, files in os.walk(self.caminho_base):
            for file in files:
                caminho_completo = Path(root) / file
                
                # ARQUIVOS PROCESSADOS (padrão: *_pr.csv, *_sp.csv, etc.)
                if file.endswith('_pr.csv') or file.endswith('_sp.csv'):
                    if 'empresas' in file.lower():
                        self.arquivos_mapeados['processados']['empresas'].append(caminho_completo)
                    elif 'estabelecimentos' in file.lower():
                        self.arquivos_mapeados['processados']['estabelecimentos'].append(caminho_completo)
                    elif 'socios' in file.lower():
                        self.arquivos_mapeados['processados']['socios'].append(caminho_completo)
                    elif 'cnae' in file.lower():
                        self.arquivos_mapeados['processados']['cnaes'].append(caminho_completo)
                    elif 'cidade' in file.lower() or 'munic' in file.lower():
                        self.arquivos_mapeados['processados']['municipios'].append(caminho_completo)
                
                # ARQUIVOS BRUTOS DA RECEITA
                file_upper = file.upper()
                if 'EMPRE' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['empresas'].append(caminho_completo)
                elif 'ESTABELE' in file_upper:
                    self.arquivos_mapeados['brutos']['estabelecimentos'].append(caminho_completo)
                elif 'SOCIO' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['socios'].append(caminho_completo)
                elif 'CNAE' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['cnaes'].append(caminho_completo)
                elif 'MUNIC' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['municipios'].append(caminho_completo)
                elif 'NATJU' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['naturezas'].append(caminho_completo)
                elif 'QUALS' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['qualificacoes'].append(caminho_completo)
                elif 'PAIS' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['paises'].append(caminho_completo)
                elif 'MOTIC' in file_upper and 'CSV' in file_upper:
                    self.arquivos_mapeados['brutos']['motivos'].append(caminho_completo)
        
        # Exibir resumo
        print("\n📊 ARQUIVOS PROCESSADOS (prontos):")
        for tipo, lista in self.arquivos_mapeados['processados'].items():
            print(f"  • {tipo.upper()}: {len(lista)}")
        
        print("\n📊 ARQUIVOS BRUTOS (Receita Federal):")
        for tipo, lista in self.arquivos_mapeados['brutos'].items():
            print(f"  • {tipo.upper()}: {len(lista)}")
        
        return self.arquivos_mapeados
    
    def criar_tabelas(self):
        """Cria estrutura das tabelas"""
        
        print("\n" + "="*70)
        print("🏗️  CRIANDO ESTRUTURA")
        print("="*70)
        
        # EMPRESAS
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS empresas (
                cnpj_basico VARCHAR,
                razao_social VARCHAR,
                natureza_juridica VARCHAR,
                qualificacao_responsavel VARCHAR,
                capital_social DECIMAL(18,2),
                porte VARCHAR,
                ente_federativo VARCHAR,
                estado VARCHAR
            )
        """)
        
        # ESTABELECIMENTOS
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS estabelecimentos (
                cnpj_basico VARCHAR,
                cnpj_ordem VARCHAR,
                cnpj_dv VARCHAR,
                cnpj_completo VARCHAR,
                matriz_filial VARCHAR,
                nome_fantasia VARCHAR,
                situacao_cadastral VARCHAR,
                data_situacao_cadastral VARCHAR,
                motivo_situacao_cadastral VARCHAR,
                nome_cidade_exterior VARCHAR,
                pais VARCHAR,
                data_inicio_atividade VARCHAR,
                cnae_fiscal_principal VARCHAR,
                cnae_fiscal_secundaria VARCHAR,
                tipo_logradouro VARCHAR,
                logradouro VARCHAR,
                numero VARCHAR,
                complemento VARCHAR,
                bairro VARCHAR,
                cep VARCHAR,
                uf VARCHAR,
                municipio VARCHAR,
                ddd1 VARCHAR,
                telefone1 VARCHAR,
                ddd2 VARCHAR,
                telefone2 VARCHAR,
                ddd_fax VARCHAR,
                fax VARCHAR,
                email VARCHAR,
                situacao_especial VARCHAR,
                data_situacao_especial VARCHAR,
                estado VARCHAR
            )
        """)
        
        # SOCIOS
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS socios (
                cnpj_basico VARCHAR,
                identificador_socio VARCHAR,
                nome_socio VARCHAR,
                cpf_cnpj_socio VARCHAR,
                qualificacao_socio VARCHAR,
                data_entrada VARCHAR,
                pais VARCHAR,
                representante_legal VARCHAR,
                nome_representante VARCHAR,
                qualificacao_representante VARCHAR,
                faixa_etaria VARCHAR,
                estado VARCHAR
            )
        """)
        
        # TABELAS AUXILIARES
        for tabela in ['municipios', 'cnaes', 'naturezas', 'qualificacoes', 'paises', 'motivos']:
            self.conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {tabela} (
                    codigo VARCHAR,
                    descricao VARCHAR
                )
            """)
        
        print("✅ Tabelas criadas")
    
    def carregar_arquivos_processados(self):
        """Carrega arquivos já processados (empresas_pr.csv, etc.)"""
        
        print("\n" + "="*70)
        print("📥 CARREGANDO ARQUIVOS PROCESSADOS")
        print("="*70)
        
        # EMPRESAS
        if self.arquivos_mapeados['processados']['empresas']:
            print("\n📋 Carregando EMPRESAS processadas...")
            for arquivo in tqdm(self.arquivos_mapeados['processados']['empresas']):
                estado = arquivo.stem.split('_')[-1].upper()  # Extrair PR, SP, etc.
                
                try:
                    # Detectar delimitador
                    with open(arquivo, 'r', encoding='utf-8') as f:
                        primeira_linha = f.readline()
                        delim = ';' if ';' in primeira_linha else ','
                    
                    self.conn.execute(f"""
                        INSERT INTO empresas 
                        SELECT 
                            V1 as cnpj_basico,
                            V2 as razao_social,
                            CAST(V3 AS VARCHAR) as natureza_juridica,
                            CAST(V4 AS VARCHAR) as qualificacao_responsavel,
                            V5 as capital_social,
                            CAST(V6 AS VARCHAR) as porte,
                            V7 as ente_federativo,
                            '{estado}' as estado
                        FROM read_csv(
                            '{arquivo}',
                            delim='{delim}',
                            header=true,
                            ignore_errors=true,
                            null_padding=true
                        )
                    """)
                except Exception as e:
                    print(f"⚠️ Erro em {arquivo.name}: {e}")
            
            total = self.conn.execute("SELECT COUNT(*) FROM empresas").fetchone()[0]
            print(f"✅ Total: {total:,} empresas")
        
        # ESTABELECIMENTOS
        if self.arquivos_mapeados['processados']['estabelecimentos']:
            print("\n🏢 Carregando ESTABELECIMENTOS processados...")
            for arquivo in tqdm(self.arquivos_mapeados['processados']['estabelecimentos']):
                estado = arquivo.stem.split('_')[-1].upper()
                
                try:
                    with open(arquivo, 'r', encoding='utf-8') as f:
                        primeira_linha = f.readline()
                        delim = ';' if ';' in primeira_linha else ','
                    
                    self.conn.execute(f"""
                        INSERT INTO estabelecimentos 
                        SELECT 
                            V1 as cnpj_basico,
                            V2 as cnpj_ordem,
                            V3 as cnpj_dv,
                            V1 || V2 || V3 as cnpj_completo,
                            V4 as matriz_filial,
                            V5 as nome_fantasia,
                            V6 as situacao_cadastral,
                            V7 as data_situacao_cadastral,
                            V8 as motivo_situacao_cadastral,
                            V9 as nome_cidade_exterior,
                            V10 as pais,
                            V11 as data_inicio_atividade,
                            V12 as cnae_fiscal_principal,
                            V13 as cnae_fiscal_secundaria,
                            V14 as tipo_logradouro,
                            V15 as logradouro,
                            V16 as numero,
                            V17 as complemento,
                            V18 as bairro,
                            V19 as cep,
                            V20 as uf,
                            V21 as municipio,
                            V22 as ddd1,
                            V23 as telefone1,
                            V24 as ddd2,
                            V25 as telefone2,
                            V26 as ddd_fax,
                            V27 as fax,
                            V28 as email,
                            V29 as situacao_especial,
                            V30 as data_situacao_especial,
                            '{estado}' as estado
                        FROM read_csv(
                            '{arquivo}',
                            delim='{delim}',
                            header=true,
                            ignore_errors=true,
                            null_padding=true
                        )
                    """)
                except Exception as e:
                    print(f"⚠️ Erro em {arquivo.name}: {e}")
            
            total = self.conn.execute("SELECT COUNT(*) FROM estabelecimentos").fetchone()[0]
            print(f"✅ Total: {total:,} estabelecimentos")
        
        # SÓCIOS
        if self.arquivos_mapeados['processados']['socios']:
            print("\n👥 Carregando SÓCIOS processados...")
            for arquivo in tqdm(self.arquivos_mapeados['processados']['socios']):
                estado = arquivo.stem.split('_')[-1].upper()
                
                try:
                    with open(arquivo, 'r', encoding='utf-8') as f:
                        primeira_linha = f.readline()
                        delim = ';' if ';' in primeira_linha else ','
                    
                    # Primeiro, vamos ver quantas colunas tem
                    df_sample = pd.read_csv(arquivo, sep=delim, nrows=1)
                    n_colunas = len(df_sample.columns)
                    
                    # Ajustar mapeamento conforme número de colunas
                    if n_colunas >= 11:
                        self.conn.execute(f"""
                            INSERT INTO socios 
                            SELECT 
                                V1 as cnpj_basico,
                                V2 as identificador_socio,
                                V3 as nome_socio,
                                V4 as cpf_cnpj_socio,
                                V5 as qualificacao_socio,
                                V6 as data_entrada,
                                V7 as pais,
                                V8 as representante_legal,
                                V9 as nome_representante,
                                V10 as qualificacao_representante,
                                V11 as faixa_etaria,
                                '{estado}' as estado
                            FROM read_csv(
                                '{arquivo}',
                                delim='{delim}',
                                header=true,
                                ignore_errors=true,
                                null_padding=true
                            )
                        """)
                except Exception as e:
                    print(f"⚠️ Erro em {arquivo.name}: {e}")
            
            total = self.conn.execute("SELECT COUNT(*) FROM socios").fetchone()[0]
            print(f"✅ Total: {total:,} sócios")
        
        # TABELAS AUXILIARES
        print("\n📚 Carregando tabelas auxiliares...")
        
        # CNAEs
        if self.arquivos_mapeados['processados']['cnaes']:
            arquivo = self.arquivos_mapeados['processados']['cnaes'][0]
            try:
                self.conn.execute(f"""
                    INSERT INTO cnaes 
                    SELECT V1 as codigo, V2 as descricao
                    FROM read_csv('{arquivo}', delim=',', header=true, ignore_errors=true)
                """)
                print("  ✅ CNAEs")
            except Exception as e:
                print(f"  ⚠️ CNAEs: {e}")
        
        # Municípios
        if self.arquivos_mapeados['processados']['municipios']:
            arquivo = self.arquivos_mapeados['processados']['municipios'][0]
            try:
                self.conn.execute(f"""
                    INSERT INTO municipios 
                    SELECT V1 as codigo, V2 as descricao
                    FROM read_csv('{arquivo}', delim=',', header=true, ignore_errors=true)
                """)
                print("  ✅ Municípios")
            except Exception as e:
                print(f"  ⚠️ Municípios: {e}")
    
    def criar_view_completa(self):
        """Cria view consolidada"""
        
        print("\n" + "="*70)
        print("🔗 CRIANDO VIEW CONSOLIDADA")
        print("="*70)
        
        self.conn.execute("""
            CREATE OR REPLACE VIEW vw_cnpj_completo AS
            SELECT 
                est.cnpj_completo,
                est.cnpj_basico,
                e.razao_social,
                est.nome_fantasia,
                e.capital_social,
                CASE 
                    WHEN e.porte = '0' OR e.porte = '00' THEN 'NAO INFORMADO'
                    WHEN e.porte = '1' OR e.porte = '01' THEN 'MICRO'
                    WHEN e.porte = '3' OR e.porte = '03' THEN 'PEQUENA'
                    WHEN e.porte = '5' OR e.porte = '05' THEN 'MEDIA'
                    WHEN e.porte = '7' OR e.porte = '07' THEN 'GRANDE'
                    ELSE 'OUTROS'
                END as porte,
                CASE
                    WHEN est.matriz_filial = '1' THEN 'MATRIZ'
                    WHEN est.matriz_filial = '2' THEN 'FILIAL'
                    ELSE 'INDEFINIDO'
                END as tipo_estabelecimento,
                CASE 
                    WHEN est.situacao_cadastral = '1' OR est.situacao_cadastral = '01' THEN 'NULA'
                    WHEN est.situacao_cadastral = '2' OR est.situacao_cadastral = '02' THEN 'ATIVA'
                    WHEN est.situacao_cadastral = '3' OR est.situacao_cadastral = '03' THEN 'SUSPENSA'
                    WHEN est.situacao_cadastral = '4' OR est.situacao_cadastral = '04' THEN 'INAPTA'
                    WHEN est.situacao_cadastral = '8' OR est.situacao_cadastral = '08' THEN 'BAIXADA'
                    ELSE 'OUTROS'
                END as situacao,
                est.data_inicio_atividade,
                est.cnae_fiscal_principal,
                cnae.descricao as cnae_descricao,
                est.logradouro,
                est.numero,
                est.complemento,
                est.bairro,
                est.cep,
                est.uf as estado,
                mun.descricao as municipio,
                est.ddd1,
                est.telefone1,
                est.email,
                nat.descricao as natureza_juridica
            FROM estabelecimentos est
            LEFT JOIN empresas e ON est.cnpj_basico = e.cnpj_basico
            LEFT JOIN municipios mun ON est.municipio = mun.codigo
            LEFT JOIN cnaes cnae ON est.cnae_fiscal_principal = cnae.codigo
            LEFT JOIN naturezas nat ON e.natureza_juridica = nat.codigo
        """)
        
        total = self.conn.execute("SELECT COUNT(*) FROM vw_cnpj_completo").fetchone()[0]
        print(f"✅ View criada: {total:,} registros")
    
    def criar_indices(self):
        """Cria índices"""
        
        print("\n" + "="*70)
        print("⚡ CRIANDO ÍNDICES")
        print("="*70)
        
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_emp_cnpj ON empresas(cnpj_basico)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_est_cnpj ON estabelecimentos(cnpj_basico)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_est_uf ON estabelecimentos(uf)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_est_situacao ON estabelecimentos(situacao_cadastral)")
        
        print("✅ Índices criados")
    
    def estatisticas(self):
        """Exibe estatísticas"""
        
        print("\n" + "="*70)
        print("📊 ESTATÍSTICAS")
        print("="*70)
        
        total_emp = self.conn.execute("SELECT COUNT(*) FROM empresas").fetchone()[0]
        total_est = self.conn.execute("SELECT COUNT(*) FROM estabelecimentos").fetchone()[0]
        total_soc = self.conn.execute("SELECT COUNT(*) FROM socios").fetchone()[0]
        
        print(f"\n  • Empresas: {total_emp:,}")
        print(f"  • Estabelecimentos: {total_est:,}")
        print(f"  • Sócios: {total_soc:,}")
        
        # Por estado
        print("\n📍 Por estado:")
        df_estados = self.conn.execute("""
            SELECT uf, COUNT(*) as total
            FROM estabelecimentos
            GROUP BY uf
            ORDER BY total DESC
        """).fetchdf()
        print(df_estados.to_string(index=False))
        
        # Tamanho do banco
        tamanho_gb = self.db_path.stat().st_size / (1024**3)
        print(f"\n💾 Tamanho do banco: {tamanho_gb:.2f} GB")
    
    def consultar(self, sql):
        """Executa SQL"""
        return self.conn.execute(sql).fetchdf()
    
    def fechar(self):
        """Fecha conexão"""
        self.conn.close()
        print("\n✅ Conexão fechada")


def processar_todos_estados(caminho_base):
    """
    Processa todos os estados disponíveis
    
    Args:
        caminho_base (str): Pasta base com subpastas de estados
    """
    
    print("\n" + "="*70)
    print("🚀 PROCESSADOR CNPJ - TODOS OS ESTADOS")
    print("="*70)
    print(f"⏰ Início: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    inicio = datetime.now()
    
    try:
        processador = ProcessadorCNPJ_Adaptado(caminho_base)
        processador.mapear_arquivos()
        processador.criar_tabelas()
        processador.carregar_arquivos_processados()
        processador.criar_view_completa()
        processador.criar_indices()
        processador.estatisticas()
        
        duracao = datetime.now() - inicio
        print("\n" + "="*70)
        print(f"✅ CONCLUÍDO!")
        print(f"⏱️  Tempo: {duracao}")
        print(f"💾 Banco: {processador.db_path}")
        print("="*70)
        
        return processador
        
    except Exception as e:
        print(f"\n❌ ERRO: {e}")
        import traceback
        traceback.print_exc()
        raise


# ========== EXECUTAR ==========

if __name__ == "__main__":
    processador = processar_todos_estados(
        caminho_base=r'D:\CNPJ_BR\Agosto-25\pr'
    )
    
    # Consulta exemplo
    print("\n" + "="*70)
    print("🔍 TOP 10 MUNICÍPIOS - PR")
    print("="*70)
    
    df = processador.consultar("""
        SELECT 
            municipio,
            COUNT(*) as total,
            SUM(CASE WHEN situacao = 'ATIVA' THEN 1 ELSE 0 END) as ativas,
            SUM(CASE WHEN tipo_estabelecimento = 'MATRIZ' THEN 1 ELSE 0 END) as matrizes
        FROM vw_cnpj_completo
        WHERE estado = 'PR'
        GROUP BY municipio
        ORDER BY total DESC
        LIMIT 10
    """)
    print(df)
    
    processador.fechar()
