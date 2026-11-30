"""Teste de ponta a ponta da interface: preenche o formulario e confere o painel.

Executar dentro do container do app:  python - < producao/bench/teste_interface.py
"""
import sys

from streamlit.testing.v1 import AppTest

app = AppTest.from_file("/app/app.py", default_timeout=90)
app.run()
assert not app.exception, app.exception


def caixa(prefixo):
    return next(s for s in app.selectbox if s.label.lower().startswith(prefixo))


uf = caixa("unidade da federa")
uf.select("Santa Catarina").run()
municipio = caixa("munic")
municipio.select(next(o for o in municipio.options if o.startswith("Palhoça ("))).run()
next(n for n in app.number_input if n.label == "Sua nota").set_value(650.0)
next(n for n in app.number_input if n.label == "Idade").set_value(19)
next(b for b in app.button if b.label == "Comparar minha nota").click().run()

assert not app.exception, [e.value for e in app.exception]
assert not app.error, [e.value for e in app.error]
resultado = app.session_state["resultado"]
assert resultado is not None, "o painel nao foi gerado"
posicao = resultado["posicao"]
print(f"OK interface: UF={resultado['uf']} area={resultado['area']} nivel={posicao['nivel_inse']} "
      f"percentil={posicao['percentil_usuario']} grupo={posicao['tamanho_grupo']}")
print(f"elementos renderizados: markdown={len(app.markdown)} caixas={len(app.selectbox)} excecoes={len(app.exception)}")
sys.exit(0)
