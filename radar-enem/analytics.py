"""Camada analytics: pre-calcula o que nao depende do candidato.

Gerar (uma vez, apos a extracao):   python analytics.py 2023

Cria em dados/dados_{ano}/analytics/:
  base.parquet               candidatos ja cruzados com o INSE, so com as colunas usadas pelo app
  media_por_nivel.parquet    media por area em cada nivel INSE
  estatisticas_areas.parquet media, mediana e percentis por area
  medias_uf.parquet          media por area em cada UF
  medias_municipio.parquet   media e ranking dos municipios de todas as UFs

Os calculos sao os mesmos do tabela.py; muda apenas o momento em que rodam.
Para desligar (comparacao de desempenho): RADAR_ANALYTICS=0
"""

import os
import sys
from functools import cache

import polars as pl

import extrator_microdados as extrator
import tabela

AGREGADOS = ('media_por_nivel', 'estatisticas_areas', 'medias_uf', 'medias_municipio')

# Inteiros pequenos ocupam 1 byte em vez de 8. As notas continuam em precisao total,
# para o percentil ser identico ao calculado sobre os dados originais.
COLUNAS_PERFIL = ['TP_FAIXA_ETARIA', 'TP_COR_RACA', 'TP_NACIONALIDADE',
                  'TP_ST_CONCLUSAO', 'TP_ANO_CONCLUIU', 'IN_TREINEIRO', 'CO_UF_REF']


def pasta(ano: int):
    return extrator.pasta_ano(ano) / 'analytics'


def ativo(ano: int) -> bool:
    if os.getenv('RADAR_ANALYTICS', '1') == '0':
        return False
    return all((pasta(ano) / f'{nome}.parquet').exists() for nome in ('base', *AGREGADOS))


def ler_base(ano: int) -> pl.DataFrame:
    return pl.read_parquet(pasta(ano) / 'base.parquet')


@cache
def ler_agregados(ano: int) -> dict[str, pl.DataFrame]:
    return {nome: pl.read_parquet(pasta(ano) / f'{nome}.parquet') for nome in AGREGADOS}


def municipios_da_uf(ano: int, co_uf: int) -> pl.DataFrame:
    df = ler_agregados(ano)['medias_municipio']
    return df.filter(pl.col('CO_UF_FILTRO') == co_uf).drop('CO_UF_FILTRO')


def gerar(ano: int):
    """Calcula a partir da camada processed e grava a camada analytics."""
    os.environ['RADAR_ANALYTICS'] = '0'
    import main  # importado aqui para evitar ciclo (main importa este modulo)

    if ano != main.ano_atual():
        raise ValueError(f'O app usa o ano {main.ano_atual()}; extraia-o antes de gerar a camada analytics.')

    df_nivel = main._df_nivel()
    _, df_municipios = main._inse()
    destino = pasta(ano)
    destino.mkdir(parents=True, exist_ok=True)

    base = df_nivel.select(*tabela.COLUNAS_NOTA, 'NIVEL_ESTIMADO', 'TP_SEXO', *COLUNAS_PERFIL).with_columns(
        pl.col('NIVEL_ESTIMADO').cast(pl.Categorical),
        *[pl.col(coluna).cast(pl.Int8) for coluna in COLUNAS_PERFIL],
    )
    saidas = {
        'base': base,
        'media_por_nivel': tabela.calcular_media_por_nivel(df_nivel),
        'estatisticas_areas': tabela.distribuicao_notas(df_nivel),
        'medias_uf': tabela.medias_por_uf(df_nivel, df_municipios),
        'medias_municipio': pl.concat([
            tabela.medias_por_municipio(df_nivel, df_municipios, co_uf)
            .with_columns(pl.lit(co_uf).alias('CO_UF_FILTRO'))
            for co_uf in tabela.ufs(df_municipios)['CO_UF']
        ]),
    }
    for nome, df in saidas.items():
        arquivo = destino / f'{nome}.parquet'
        df.write_parquet(arquivo, compression='zstd')
        print(f'{arquivo}  linhas={df.height}  {arquivo.stat().st_size / 1024 / 1024:.2f} MB')


if __name__ == '__main__':
    gerar(int(sys.argv[1]) if len(sys.argv) > 1 else max(extrator.ANOS_INSE))
