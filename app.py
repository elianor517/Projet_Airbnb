import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Airbnb à Paris", layout="wide")

fichier = Path(os.environ.get(
    "AIRBNB_LISTINGS",
    "/content/drive/MyDrive/data_airbnb/listings_propre.parquet",
))

@st.cache_data
def charger_annonces(chemin, modification):
    return pd.read_parquet(chemin)

def pourcentage(proportion):
    return f"{100 * proportion:.2f} %".replace(".", ",")

def lire_equipements(valeur):
    if isinstance(valeur, str):
        try:
            valeur = json.loads(valeur)
        except ValueError:
            return None

    if not isinstance(valeur, (list, tuple)) and not hasattr(valeur, "tolist"):
        return None

    return [str(element).lower() for element in valeur]

st.title("Airbnb à Paris")
st.caption("Source · Inside Airbnb · Snapshot du 16 septembre 2026")

if not fichier.is_file():
    st.error(f"Fichier nettoyé introuvable : {fichier}. Monte Google Drive avant de lancer l’application.")
    st.stop()

annonces = charger_annonces(fichier, fichier.stat().st_mtime).copy()
annonces["active"] = annonces["number_of_reviews_ltm"].ge(1).fillna(False)
annonces["multi"] = annonces["calculated_host_listings_count"].ge(2).fillna(False)

st.sidebar.header("Filtres")
quartiers = st.sidebar.multiselect(
    "Arrondissements",
    sorted(annonces["neighbourhood_cleansed"].dropna().unique()),
    help="Sans sélection, tous les arrondissements sont inclus.",
)
types = st.sidebar.multiselect(
    "Types de logement",
    sorted(annonces["room_type"].dropna().unique()),
    help="Sans sélection, tous les types sont inclus.",
)
capacite_max = int(annonces["accommodates"].max())
capacites = st.sidebar.slider(
    "Capacité d’accueil", 1, capacite_max, (1, capacite_max)
)
multi_uniquement = st.sidebar.checkbox("Hôtes multi-annonces uniquement")

selection = annonces["accommodates"].between(*capacites)
if quartiers:
    selection &= annonces["neighbourhood_cleansed"].isin(quartiers)
if types:
    selection &= annonces["room_type"].isin(types)
if multi_uniquement:
    selection &= annonces["multi"]

base = annonces.loc[selection].copy()

if base.empty:
    st.info("Aucune annonce ne correspond à ces filtres.")
    st.stop()

marche, investir, produit = st.tabs(["Le marché", "Où investir", "Quel produit"])

with marche:
    st.header("Le marché")
    total, volume, part, concurrence = st.columns(4)
    total.metric("Annonces", f"{len(base):,}".replace(",", " "))
    volume.metric("Annonces actives", f"{base['active'].sum():,}".replace(",", " "))
    part.metric("Part active", pourcentage(base["active"].mean()))
    concurrence.metric("Part gérée par des hôtes multi-annonces", pourcentage(base["multi"].mean()))
    st.caption(
        "Active : au moins un avis sur 12 mois. "
        "Hôte multi-annonces : au moins deux annonces, selon la définition du notebook B."
    )

with investir:
    st.header("Où investir")

    activite = (
        base.groupby("neighbourhood_cleansed", observed=True)["active"]
        .sum()
        .rename("Annonces actives")
        .reset_index()
        .sort_values("Annonces actives")
    )
    st.plotly_chart(px.bar(
        activite, x="Annonces actives", y="neighbourhood_cleansed",
        title="Annonces actives par arrondissement",
        labels={"neighbourhood_cleansed": "Arrondissement"},
    ))

    logements_entiers = base.loc[base["room_type"].eq("Entire home/apt")]
    revenus = (
        logements_entiers.groupby("neighbourhood_cleansed", observed=True)
        ["estimated_revenue_l365d"].median().dropna()
        .rename("Revenu médian").reset_index().sort_values("Revenu médian")
    )
    if revenus.empty:
        st.info("Le graphique de revenu nécessite des logements entiers avec un revenu renseigné.")
    else:
        st.plotly_chart(px.bar(
            revenus, x="Revenu médian", y="neighbourhood_cleansed",
            title="Revenu annuel estimé médian des logements entiers",
            labels={
                "neighbourhood_cleansed": "Arrondissement",
                "Revenu médian": "Revenu annuel médian (unité du fichier)",
            },
        ))

    licence = base["license"].astype("string").str.strip().str.lower()
    renseignee = licence.notna() & ~licence.isin(["", "missing", "nan", "none", "<na>"])
    licences = (
        base.assign(renseignee=renseignee)
        .groupby("room_type", observed=True)["renseignee"]
        .mean().mul(100).rename("Part renseignée (%)").reset_index()
    )
    st.plotly_chart(px.bar(
        licences, x="room_type", y="Part renseignée (%)",
        title="Champ license renseigné par type de logement",
        labels={"room_type": "Type de logement"},
    ).update_yaxes(range=[0, 100]))
    st.markdown(
        "**Cadre légal.** Le graphique mesure la présence d’une valeur dans "
        "`license`. L’analyse de Q4 distingue notamment les valeurs au format "
        "parisien attendu, les mentions « bail mobilité » et les exemptions. "
        "Pour déterminer le régime applicable au bien, se reporter à A1 et à Q4."
    )

with produit:
    st.header("Quel produit")

    produits = base.loc[
        base["active"]
        & base["room_type"].eq("Entire home/apt")
        & base["price"].gt(0)
        & base["accommodates"].gt(0)
    ].copy()

    if produits.empty:
        st.info("Cette section nécessite des logements entiers actifs avec un prix positif.")
    else:
        equipements = {
            "Climatisation": ("air conditioning", "central ac", "portable ac"),
            "Lave-vaisselle": ("dishwasher",),
            "Arrivée autonome": ("self check-in",),
        }
        listes = produits["amenities"].map(lire_equipements)
        resultats = []

        for equipement, mots_cles in equipements.items():
            presence = listes.map(
                lambda elements: (
                    any(mot in element for element in elements for mot in mots_cles)
                    if elements is not None else None
                )
            )
            for present, groupe in [(True, "Avec"), (False, "Sans")]:
                prix = produits.loc[presence.eq(present), "price"]
                resultats.append({
                    "Équipement": equipement,
                    "Groupe": groupe,
                    "Prix médian": prix.median(),
                    "Nombre d’annonces": len(prix),
                })

        st.plotly_chart(px.bar(
            pd.DataFrame(resultats), x="Équipement", y="Prix médian",
            color="Groupe", barmode="group", hover_data=["Nombre d’annonces"],
            title="Prix médian avec et sans équipement",
            labels={"Prix médian": "Prix médian par nuit (unité du fichier)"},
        ))
        st.caption("Comparaison descriptive. Les écarts ajustés sont présentés en C1.")

        produits["prix_personne"] = produits["price"] / produits["accommodates"]
        if produits["prix_personne"].nunique() < 2:
            st.info("Les prix par personne sont identiques dans cette sélection.")
        else:
            produits["groupe_prix"] = pd.qcut(
                produits["prix_personne"], q=10, duplicates="drop"
            ).cat.codes + 1
            occupation = (
                produits.groupby("groupe_prix", as_index=False)
                .agg(
                    prix_median=("prix_personne", "median"),
                    nuits_medianes=("estimated_occupancy_l365d", "median"),
                )
            )
            st.plotly_chart(px.line(
                occupation, x="groupe_prix", y="nuits_medianes",
                markers=True, hover_data={"prix_median": ":.2f"},
                title="Occupation estimée selon le prix par personne",
                labels={
                    "groupe_prix": "Groupe de prix, du moins cher au plus cher",
                    "nuits_medianes": "Nuits occupées médianes estimées sur 12 mois",
                    "prix_median": "Prix médian par personne (unité du fichier)",
                },
            ).update_xaxes(dtick=1))
