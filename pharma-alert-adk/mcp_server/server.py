"""Serveur MCP (Streamable HTTP, port 8001) : expose les requêtes BigQuery aux agents."""
from mcp.server.fastmcp import FastMCP

from . import queries as q

mcp = FastMCP("pharmacovigilance", host="127.0.0.1", port=8001)


@mcp.tool()
def donnees_disponibles() -> dict:
    """PÉRIODE : dates min/max des données et dernière année COMPLÈTE à utiliser pour comparer."""
    return q.donnees_disponibles()


@mcp.tool()
def resoudre_medicament(nom: str) -> list:
    """TABLE DE CORRESPONDANCE : convertit un nom saisi (marque, nom commercial, faute) en
    substance normalisée + classe pharmacologique, avec le nombre de rapports."""
    return q.resoudre_medicament(nom)


@mcp.tool()
def trouver_hausses(substance: str, annee: int, top: int = 10) -> list:
    """QUOI augmente ? Effets indésirables en hausse entre annee-1 et annee pour une substance."""
    return q.trouver_hausses(substance, annee, top)


@mcp.tool()
def evaluer_risque(substance: str, effet: str, annee: int) -> list:
    """QUELLE GRAVITÉ ? Taux de cas graves/décès/hospitalisations, âge médian, score SQL."""
    return q.evaluer_risque(substance, effet, annee)


@mcp.tool()
def comparer_au_marche(substance: str, effet: str, annee: int) -> dict:
    """MÉDICAMENT OU MARCHÉ ? Taux de l'effet pour la substance, sa classe et tous les médicaments."""
    return q.comparer_au_marche(substance, effet, annee)


@mcp.tool()
def detail_effet(substance: str, effet: str, depuis_annee: int) -> list:
    """DEPUIS QUAND ? Série mensuelle des déclarations (total et graves)."""
    return q.detail_effet(substance, effet, depuis_annee)


@mcp.tool()
def exemples_rapports(substance: str, effet: str, annee: int) -> list:
    """DANS QUEL CONTEXTE ? Rapports graves : âge, sexe, décès, hospitalisation, co-suspects."""
    return q.exemples_rapports(substance, effet, annee)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
