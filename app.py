import re
from io import BytesIO
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Controle por Extrato OFX", layout="wide")

RULES = [
    (["ENEL", "ENERGETICA"], "Energia"),
    (["CAGECE", "AGUA", "ÁGUA"], "Água"),
    (["STONE", "MAGALUPAY", "TARIFA", "TAXA"], "Taxas financeiras"),
    (["MERCADO", "SUPERMERCADO", "ATACADAO", "ATACADÃO", "ASSAI", "ASSAÍ"], "Compras / Insumos"),
    (["IFOOD", "RAPPI", "UBER"], "Plataformas"),
    (["MARCUS PEREIRA DA SILVA FILHO"], "Folha / Pessoas"),
    (["FRANCISCO REGIS FONTINELE COSTA"], "Folha / Pessoas"),
    (["MARIA FABIANA BARBOSA"], "Folha / Pessoas"),
    (["PAULO FERREIRA ROCHA"], "Folha / Pessoas"),
    (["FABIANA GOMES LIMA"], "Folha / Pessoas"),
    (["ALEXANDRE CELEDONIO DA SILVA FILHO"], "Folha / Pessoas"),
    (["AYSLA KELLY VIEIRA DA SILVA"], "Folha / Pessoas"),
    (["DANIELE BARBOSA DA SILVA"], "Folha / Pessoas"),
    (["MARIA NATALIA DA COSTA"], "Folha / Pessoas"),
    (["FRANCIMAR BARBOSA SANTIAGO"], "Folha / Pessoas"),
    (["PIX", "TRANSFERENCIA", "TRANSFERÊNCIA", "TED"], "Folha / Pessoas"),
]

def money(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def extract_tag(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<]+)", block, re.I)
    return m.group(1).strip() if m else ""

def classify(description: str, direction: str) -> str:
    if direction == "entrada":
        return "Entradas"
    text = (description or "").upper()
    for terms, category in RULES:
        if any(term in text for term in terms):
            return category
    return "Outros"

def recipient_name(description: str) -> str:
    if not description:
        return "Não identificado"
    return description.split(" - ")[0].strip()

def parse_ofx(text: str) -> pd.DataFrame:
    blocks = re.findall(r"<STMTTRN>(.*?)</STMTTRN>", text, re.S | re.I)
    rows = []
    for i, block in enumerate(blocks, start=1):
        value = float(extract_tag(block, "TRNAMT") or 0)
        description = extract_tag(block, "MEMO")
        raw_date = extract_tag(block, "DTPOSTED")[:8]
        direction = "entrada" if value >= 0 else "saida"
        rows.append(
            {
                "id": extract_tag(block, "FITID") or f"tx-{i}",
                "data": pd.to_datetime(raw_date, format="%Y%m%d", errors="coerce"),
                "tipo": extract_tag(block, "TRNTYPE"),
                "descricao": description,
                "valor": value,
                "valor_abs": abs(value),
                "direcao": direction,
                "categoria": classify(description, direction),
                "favorecido": recipient_name(description) if direction == "saida" else "",
            }
        )
    return pd.DataFrame(rows)

def summary_tables(df: pd.DataFrame):
    entradas = df.loc[df["direcao"] == "entrada", "valor_abs"].sum()
    saidas = df.loc[df["direcao"] == "saida", "valor_abs"].sum()
    resultado = entradas - saidas

    categorias = (
        df[df["direcao"] == "saida"]
        .groupby("categoria", as_index=False)["valor_abs"]
        .sum()
        .sort_values("valor_abs", ascending=False)
        .rename(columns={"valor_abs": "total"})
    )

    folha = (
        df[(df["direcao"] == "saida") & (df["categoria"] == "Folha / Pessoas")]
        .groupby("favorecido", as_index=False)["valor_abs"]
        .sum()
        .sort_values("valor_abs", ascending=False)
        .rename(columns={"valor_abs": "total"})
    )

    return entradas, saidas, resultado, categorias, folha

st.title("Controle mensal automático por extrato")
st.caption("Envie o OFX e receba DRE gerencial, mapa da folha e custos por categoria.")

with st.expander("Regras atuais de classificação"):
    regras_df = pd.DataFrame(
        [{"Termos": ", ".join(terms), "Categoria": category} for terms, category in RULES]
    )
    st.dataframe(regras_df, use_container_width=True, hide_index=True)

uploaded = st.file_uploader("Envie o extrato OFX", type=["ofx", "txt", "OFX"])

if uploaded:
    raw = uploaded.read().decode("utf-8", errors="ignore")
    df = parse_ofx(raw)

    if df.empty:
        st.error("Nenhuma transação foi encontrada nesse arquivo.")
        st.stop()

    entradas, saidas, resultado, categorias, folha = summary_tables(df)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Entradas", money(entradas))
    c2.metric("Saídas", money(saidas))
    c3.metric("Resultado", money(resultado))
    c4.metric("Folha / Pessoas", money(categorias.loc[categorias["categoria"].eq("Folha / Pessoas"), "total"].sum()))

    c5, c6, c7 = st.columns(3)
    c5.metric("Energia", money(categorias.loc[categorias["categoria"].eq("Energia"), "total"].sum()))
    c6.metric("Água", money(categorias.loc[categorias["categoria"].eq("Água"), "total"].sum()))
    c7.metric("Taxas", money(categorias.loc[categorias["categoria"].eq("Taxas financeiras"), "total"].sum()))

    tab1, tab2, tab3, tab4 = st.tabs(["DRE gerencial", "Mapa da folha", "Categorias", "Transações"])

    with tab1:
        dre = pd.DataFrame(
            {"Indicador": ["Entradas", "Saídas", "Resultado"], "Valor": [entradas, saidas, resultado]}
        )
        st.dataframe(dre, use_container_width=True, hide_index=True)

    with tab2:
        st.subheader("Quem mais recebeu no mês")
        st.dataframe(folha, use_container_width=True, hide_index=True)

    with tab3:
        st.subheader("Totais por categoria")
        st.dataframe(categorias, use_container_width=True, hide_index=True)

    with tab4:
        filtro = st.text_input("Buscar por descrição, categoria ou favorecido")
        view = df.copy()
        if filtro:
            f = filtro.lower()
            mask = (
                view["descricao"].fillna("").str.lower().str.contains(f)
                | view["categoria"].fillna("").str.lower().str.contains(f)
                | view["favorecido"].fillna("").str.lower().str.contains(f)
            )
            view = view[mask]
        st.dataframe(view.sort_values("data"), use_container_width=True, hide_index=True)

    csv_data = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "Baixar transações classificadas (CSV)",
        data=csv_data,
        file_name="transacoes_classificadas.csv",
        mime="text/csv",
    )

    excel_buffer = BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Transacoes", index=False)
        categorias.to_excel(writer, sheet_name="Categorias", index=False)
        folha.to_excel(writer, sheet_name="Mapa_Folha", index=False)
        pd.DataFrame(
            {"Indicador": ["Entradas", "Saídas", "Resultado"], "Valor": [entradas, saidas, resultado]}
        ).to_excel(writer, sheet_name="DRE_Gerencial", index=False)

    st.download_button(
        "Baixar relatório completo (Excel)",
        data=excel_buffer.getvalue(),
        file_name="relatorio_financeiro_mensal.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
else:
    st.info("Envie um OFX para começar.")
