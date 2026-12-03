"""SequentialAgent « alerte_pharmacovigilance » avec comité d'experts (débat + vote)."""
import json
import os
import re
from typing import AsyncGenerator, Literal

from google.adk.agents import BaseAgent, LlmAgent, ParallelAgent, SequentialAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types
from pydantic import BaseModel, Field

try:
    from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
except ImportError:  # anciennes versions d'ADK
    from google.adk.tools.mcp_tool.mcp_toolset import McpToolset, StreamableHTTPConnectionParams

MODEL = os.getenv("MODEL", "gemini-2.5-flash")
MCP_URL = os.getenv("MCP_URL", "http://localhost:8001/mcp")

VERDICTS = ["SIGNAL_CONFIRME", "A_SURVEILLER", "FAUX_POSITIF"]
Verdict = Literal["SIGNAL_CONFIRME", "A_SURVEILLER", "FAUX_POSITIF"]


class Avis(BaseModel):
    verdict: Verdict
    confiance: int = Field(description="Entier de 1 (très incertain) à 5 (très sûr)")
    argument_cle: str = Field(description="L'argument principal, chiffré si possible")
    question_aux_collegues: str


class AvisRevise(BaseModel):
    verdict: Verdict
    confiance: int = Field(description="Entier de 1 (très incertain) à 5 (très sûr)")
    a_change_d_avis: bool
    reponse_aux_objections: str = Field(description="Ce qui t'a convaincu ou non chez les collègues")


# ------------------------------------------------------------------ 1. Enquêteur
enqueteur = LlmAgent(
    name="enqueteur",
    model=MODEL,
    tools=[McpToolset(connection_params=StreamableHTTPConnectionParams(url=MCP_URL))],
    output_key="analyse",
    instruction="""Tu es pharmacovigilant. Procédure stricte, dans cet ordre :
1. donnees_disponibles : retiens derniere_annee_complete, appelée ANNEE ci-dessous.
2. resoudre_medicament avec le nom donné par l'utilisateur (table de correspondance) : retiens la
   substance la plus déclarée ; si plusieurs substances sont plausibles, cite-les toutes dans le rapport.
3. trouver_hausses (substance, ANNEE).
4. evaluer_risque pour les 3 effets les plus en hausse.
5. comparer_au_marche pour ces 3 effets : la hausse est-elle propre au médicament, à sa classe, ou générale ?
6. detail_effet pour l'effet n°1 (depuis ANNEE - 1) : depuis quand ?
7. exemples_rapports pour l'effet n°1.
Rends un dossier d'enquête factuel : tous les chiffres tels que renvoyés par les outils, la substance et
l'ANNEE retenues. N'invente aucun chiffre et ne conclus pas sur la causalité.""",
)

# ------------------------------------------------------------------ 2. Comité : débat
EXPERTS = {
    "pharmaco": ("pharmacologue",
                 "Ton angle : plausibilité pharmacologique (mécanisme, effets déjà connus de la classe, "
                 "interactions, médicaments co-suspects)."),
    "epidemio": ("épidémiologiste / biostatisticien",
                 "Ton angle : solidité statistique (volumes, comparaison médicament / classe / marché), "
                 "biais de notification (médiatisation, nouveaux codes, effet de mode)."),
    "clinicien": ("clinicien responsable de la sécurité patient",
                  "Ton angle : gravité (décès, hospitalisations), populations touchées (âge), "
                  "caractère actionnable pour les patients."),
}


def _no_transfer():
    return dict(disallow_transfer_to_parent=True, disallow_transfer_to_peers=True)


def expert_r1(key):
    role, angle = EXPERTS[key]
    return LlmAgent(
        name=f"{key}_r1", model=MODEL, output_key=f"avis_{key}_r1", output_schema=Avis, **_no_transfer(),
        instruction=f"""Tu es {role}. {angle}
Donne un avis INDÉPENDANT sur la question : « ce signal est-il réel et préoccupant ? ».
Verdicts possibles : SIGNAL_CONFIRME, A_SURVEILLER, FAUX_POSITIF. Base-toi uniquement sur ce dossier :

{{analyse}}""")


def expert_r2(key):
    role, angle = EXPERTS[key]
    autres = [k for k in EXPERTS if k != key]
    return LlmAgent(
        name=f"{key}_r2", model=MODEL, output_key=f"avis_{key}_r2", output_schema=AvisRevise,
        **_no_transfer(),
        instruction=f"""Tu es {role}. {angle}
DÉBAT, tour 2. Ton avis initial : {{avis_{key}_r1}}
Avis de tes collègues :
- {EXPERTS[autres[0]][0]} : {{avis_{autres[0]}_r1}}
- {EXPERTS[autres[1]][0]} : {{avis_{autres[1]}_r1}}
Conteste leurs arguments les plus faibles, reconnais les plus solides, réponds à leurs questions.
Change de verdict SEULEMENT si un argument te convainc réellement ; sinon maintiens-le.
Dossier de référence :

{{analyse}}""")


comite_r1 = ParallelAgent(name="comite_tour1", sub_agents=[expert_r1(k) for k in EXPERTS])
comite_r2 = ParallelAgent(name="comite_tour2", sub_agents=[expert_r2(k) for k in EXPERTS])


# ------------------------------------------------------------------ 3. Vote déterministe
def _as_dict(x):
    if isinstance(x, dict):
        return x
    if isinstance(x, str):
        s = re.sub(r"^```(?:json)?|```$", "", x.strip(), flags=re.M).strip()
        try:
            return json.loads(s)
        except Exception:
            return {}
    return {}


def _conf(a):
    try:
        return max(1, min(5, int(a.get("confiance", 1))))
    except Exception:
        return 1


class VoteAgent(BaseAgent):
    """Vote pondéré par la confiance, calculé en Python (traçable, sans LLM)."""

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        st = ctx.session.state
        r1 = {k: _as_dict(st.get(f"avis_{k}_r1")) for k in EXPERTS}
        r2 = {k: _as_dict(st.get(f"avis_{k}_r2")) for k in EXPERTS}
        votes = {k: a for k, a in r2.items() if a.get("verdict") in VERDICTS}

        poids = {v: 0 for v in VERDICTS}
        for a in votes.values():
            poids[a["verdict"]] += _conf(a)
        total = sum(poids.values())
        classement = sorted(poids.items(), key=lambda kv: kv[1], reverse=True)

        regle = "majorité pondérée par la confiance"
        escalade = False
        if total == 0 or classement[0][1] == classement[1][1]:
            verdict, regle, escalade = "A_SURVEILLER", "égalité ou absence de votes valides", True
        else:
            verdict = classement[0][0]
        part = poids[verdict] / total if total else 0
        if len({a["verdict"] for a in votes.values()}) == 1 and len(votes) == len(EXPERTS):
            consensus = "unanime"
        elif part > 0.5:
            consensus = "majorité"
        else:
            consensus, verdict, escalade = "divisé", "A_SURVEILLER", True
            regle = "aucune majorité claire : escalade humaine"

        clin = votes.get("clinicien", {})
        if verdict == "FAUX_POSITIF" and clin.get("verdict") == "SIGNAL_CONFIRME" and _conf(clin) >= 4:
            verdict, escalade = "A_SURVEILLER", True
            regle = "principe de précaution : veto du clinicien (confiance >= 4)"

        changements = [EXPERTS[k][0] for k in EXPERTS
                       if r1[k].get("verdict") and r2[k].get("verdict")
                       and r1[k]["verdict"] != r2[k]["verdict"]]
        minorite = [{"expert": EXPERTS[k][0], "verdict": a["verdict"],
                     "argument": a.get("reponse_aux_objections", "")}
                    for k, a in votes.items() if a["verdict"] != verdict]

        decision = {"verdict_final": verdict, "consensus": consensus, "regle": regle,
                    "poids": poids, "escalade_humaine": escalade,
                    "ont_change_d_avis": changements, "opinions_minoritaires": minorite,
                    "votes_tour1": {EXPERTS[k][0]: (r1[k].get("verdict"), _conf(r1[k])) for k in EXPERTS},
                    "votes_tour2": {EXPERTS[k][0]: (r2[k].get("verdict"), _conf(r2[k])) for k in EXPERTS}}
        texte = json.dumps(decision, ensure_ascii=False, indent=2)
        yield Event(
            author=self.name,
            content=types.Content(role="model", parts=[types.Part(
                text=f"🗳️ Vote du comité : {verdict} ({consensus}) - règle : {regle}\n{texte}")]),
            actions=EventActions(state_delta={"decision": decision, "decision_texte": texte}),
        )


vote = VoteAgent(name="vote")

# ------------------------------------------------------------------ 4. Rédacteur et Vérificateur
redacteur = LlmAgent(
    name="redacteur", model=MODEL, output_key="note",
    instruction="""Rédige une note d'alerte pour l'équipe sécurité des médicaments, à partir de :
- le dossier d'enquête : {analyse}
- la décision du comité (vote) : {decision_texte}
Structure : 1) résumé et verdict du comité ; 2) effets en hausse classés par gravité ; 3) propre au
médicament, à sa classe, ou général ? ; 4) opinions minoritaires ; 5) recommandation (escalade humaine
si indiquée). Reprends les chiffres tels quels. Le verdict final est celui du vote : ne le modifie pas.""")

verificateur = LlmAgent(
    name="verificateur", model=MODEL,
    instruction="""Contrôle qualité. Compare {note} à {analyse} et à {decision_texte}.
Corrige : tout chiffre inexact, toute affirmation de causalité non étayée (les données sont des
déclarations spontanées, pas des incidences), tout écart avec le verdict du vote.
Réponds par : NOTE FINALE (corrigée), puis CORRECTIONS (liste à puces, ou « aucune »).""")

root_agent = SequentialAgent(
    name="alerte_pharmacovigilance",
    sub_agents=[enqueteur, comite_r1, comite_r2, vote, redacteur, verificateur],
)
