import json
import logging
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from backend.core.config import settings
from backend.rag.prompts import (
    ANSWER_HUMAN,
    ANSWER_SYSTEM,
    REPORT_HUMAN,
    REPORT_SYSTEM,
    RISK_HUMAN,
    RISK_SYSTEM,
    ROUTER_HUMAN,
    ROUTER_SYSTEM,
)
from backend.rag.retrieval import hybrid_retrieve

logger = logging.getLogger(__name__)

# ── LLM singleton ──────────────────────────────────────────────────────────────
_llm: ChatOpenAI | None = None


def _get_llm() -> ChatOpenAI:
    """Return or initialise the ChatOpenAI client."""
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(
            model=settings.openai_chat_model,
            openai_api_key=settings.openai_api_key,
            temperature=0.0,
        )
    return _llm


# ── Agent state schema ─────────────────────────────────────────────────────────

class AgentState(TypedDict):
    """Shared mutable state passed between all agent nodes."""

    query: str
    doc_id: str
    query_type: str                        # set by router_node
    retrieved_chunks: list[dict[str, Any]] # set by retrieval_node
    citations: list[dict[str, Any]]        # set by answer_node / risk_node
    risk_flags: list[dict[str, Any]]       # set by risk_node
    final_answer: str                      # set by answer_node / report_node
    report_markdown: str                   # set by report_node
    filename: str                          # injected by caller


# ── Node: router ───────────────────────────────────────────────────────────────

def router_node(state: AgentState) -> AgentState:
    """
    Classify the user query into one of four types:
      clause_extraction | risk_flagging | comparison | general_qa

    Updates state["query_type"].
    """
    logger.info("router_node: classifying query.")
    llm = _get_llm()

    messages = [
        SystemMessage(content=ROUTER_SYSTEM),
        HumanMessage(content=ROUTER_HUMAN.format(query=state["query"])),
    ]

    try:
        response = llm.invoke(messages)
        raw = response.content.strip().lower()
        valid = {"clause_extraction", "risk_flagging", "comparison", "general_qa"}
        query_type = raw if raw in valid else "general_qa"
        logger.info("router_node: classified as '%s'.", query_type)
        return {**state, "query_type": query_type}
    except Exception as exc:
        logger.exception("router_node failed: %s", exc)
        return {**state, "query_type": "general_qa"}


# ── Node: retrieval ─────────────────────────────────────────────────────────────

def retrieval_node(state: AgentState) -> AgentState:
    """
    Run the hybrid retrieval pipeline and populate state["retrieved_chunks"].
    """
    logger.info("retrieval_node: fetching chunks for doc_id=%s.", state["doc_id"])
    try:
        chunks = hybrid_retrieve(state["query"], state["doc_id"])
        return {**state, "retrieved_chunks": chunks}
    except Exception as exc:
        logger.exception("retrieval_node failed: %s", exc)
        return {**state, "retrieved_chunks": []}


# ── Node: answer ────────────────────────────────────────────────────────────────

def answer_node(state: AgentState) -> AgentState:
    """
    Generate a cited answer using GPT-4o for clause_extraction, comparison,
    and general_qa query types.

    Populates state["final_answer"] and state["citations"].
    """
    logger.info("answer_node: generating answer.")
    chunks = state["retrieved_chunks"]

    if not chunks:
        return {
            **state,
            "final_answer": "I could not find relevant information in the document to answer your question.",
            "citations": [],
        }

    context = "\n\n---\n\n".join(
        f"[Page {c['metadata']['page_number']} | {c['metadata']['filename']}]\n{c['text']}"
        for c in chunks
    )

    llm = _get_llm()
    messages = [
        SystemMessage(content=ANSWER_SYSTEM.format(context=context)),
        HumanMessage(content=ANSWER_HUMAN.format(query=state["query"])),
    ]

    try:
        response = llm.invoke(messages)
        answer_text = response.content.strip()

        # Build citations from retrieved chunks
        citations = [
            {
                "clause_excerpt": c["text"][:120] + "..." if len(c["text"]) > 120 else c["text"],
                "page_number": c["metadata"]["page_number"],
                "filename": c["metadata"]["filename"],
            }
            for c in chunks
        ]

        return {**state, "final_answer": answer_text, "citations": citations}

    except Exception as exc:
        logger.exception("answer_node failed: %s", exc)
        return {
            **state,
            "final_answer": f"An error occurred while generating the answer: {exc}",
            "citations": [],
        }


# ── Node: risk ──────────────────────────────────────────────────────────────────

def risk_node(state: AgentState) -> AgentState:
    """
    Analyse retrieved chunks for risky clauses.
    Produces a structured list of risk flags and a human-readable answer summary.

    Populates state["risk_flags"], state["citations"], and state["final_answer"].
    """
    logger.info("risk_node: analysing risk clauses.")
    chunks = state["retrieved_chunks"]

    if not chunks:
        return {
            **state,
            "risk_flags": [],
            "citations": [],
            "final_answer": "No relevant clauses were found to assess for risk.",
        }

    context = "\n\n---\n\n".join(
        f"[Page {c['metadata']['page_number']} | {c['metadata']['filename']}]\n{c['text']}"
        for c in chunks
    )

    llm = _get_llm()
    messages = [
        SystemMessage(content=RISK_SYSTEM.format(context=context)),
        HumanMessage(content=RISK_HUMAN.format(query=state["query"])),
    ]

    try:
        response = llm.invoke(messages)
        raw = response.content.strip()

        # Strip potential markdown fences
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        risk_flags: list[dict[str, Any]] = json.loads(raw)

        # Build citations from risk flags
        citations = [
            {
                "clause_excerpt": flag.get("excerpt", "")[:120],
                "page_number": flag.get("page_number", 0),
                "filename": flag.get("filename", state["filename"]),
            }
            for flag in risk_flags
        ]

        # Human-readable summary
        high = [f for f in risk_flags if f.get("risk_level") == "HIGH"]
        medium = [f for f in risk_flags if f.get("risk_level") == "MEDIUM"]
        low = [f for f in risk_flags if f.get("risk_level") == "LOW"]

        summary_lines = [
            f"**Risk Analysis Results** — {len(risk_flags)} clause(s) reviewed.\n",
            f"- 🔴 **HIGH risk:** {len(high)} clause(s)",
            f"- 🟡 **MEDIUM risk:** {len(medium)} clause(s)",
            f"- 🟢 **LOW risk:** {len(low)} clause(s)\n",
        ]

        for flag in high:
            summary_lines.append(
                f"**[HIGH]** {flag['clause_name']} (Page {flag['page_number']}): "
                f"{flag['risk_reasoning']}"
            )

        answer_text = "\n".join(summary_lines)

        return {
            **state,
            "risk_flags": risk_flags,
            "citations": citations,
            "final_answer": answer_text,
        }

    except json.JSONDecodeError as exc:
        logger.exception("risk_node: JSON parse error: %s", exc)
        return {
            **state,
            "risk_flags": [],
            "citations": [],
            "final_answer": "Risk analysis completed but response could not be parsed.",
        }
    except Exception as exc:
        logger.exception("risk_node failed: %s", exc)
        return {
            **state,
            "risk_flags": [],
            "citations": [],
            "final_answer": f"Risk analysis error: {exc}",
        }


# ── Node: report ────────────────────────────────────────────────────────────────

def report_node(state: AgentState) -> AgentState:
    """
    Generate a full structured Markdown risk report using GPT-4o.
    This node is called by the /api/reports/risk endpoint (not the chat flow).

    Populates state["report_markdown"].
    """
    logger.info("report_node: generating risk report for '%s'.", state["filename"])

    risk_flags = state.get("risk_flags", [])
    if not risk_flags:
        return {
            **state,
            "report_markdown": "# Risk Report\n\nNo risk clauses were identified.",
        }

    llm = _get_llm()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    system_prompt = REPORT_SYSTEM.format(
        filename=state["filename"],
        timestamp=timestamp,
        risk_clauses_json=json.dumps(risk_flags, indent=2),
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=REPORT_HUMAN),
    ]

    try:
        response = llm.invoke(messages)
        return {**state, "report_markdown": response.content.strip()}
    except Exception as exc:
        logger.exception("report_node failed: %s", exc)
        return {
            **state,
            "report_markdown": f"# Risk Report\n\nReport generation failed: {exc}",
        }


# ── Conditional routing ─────────────────────────────────────────────────────────

def _route_after_retrieval(
    state: AgentState,
) -> Literal["answer_node", "risk_node"]:
    """
    Decide which node handles the query after retrieval.
    risk_flagging → risk_node; everything else → answer_node.
    """
    if state["query_type"] == "risk_flagging":
        return "risk_node"
    return "answer_node"


# ── Graph construction ──────────────────────────────────────────────────────────

def _build_graph() -> Any:
    """Assemble and compile the LangGraph state machine."""
    graph = StateGraph(AgentState)

    graph.add_node("router_node", router_node)
    graph.add_node("retrieval_node", retrieval_node)
    graph.add_node("answer_node", answer_node)
    graph.add_node("risk_node", risk_node)
    graph.add_node("report_node", report_node)

    graph.set_entry_point("router_node")
    graph.add_edge("router_node", "retrieval_node")
    graph.add_conditional_edges(
        "retrieval_node",
        _route_after_retrieval,
        {"answer_node": "answer_node", "risk_node": "risk_node"},
    )
    graph.add_edge("answer_node", END)
    graph.add_edge("risk_node", END)
    graph.add_edge("report_node", END)

    return graph.compile()


# Compiled graph — imported by route handlers
compiled_graph = _build_graph()


# ── Public helpers ──────────────────────────────────────────────────────────────

def run_query(query: str, doc_id: str, filename: str) -> AgentState:
    """
    Execute the full agent pipeline for a user query.

    Args:
        query:    User's natural language question.
        doc_id:   UUID string of the target document.
        filename: Original filename (used in citations and reports).

    Returns:
        Final AgentState with final_answer, citations, query_type populated.
    """
    initial: AgentState = {
        "query": query,
        "doc_id": doc_id,
        "query_type": "",
        "retrieved_chunks": [],
        "citations": [],
        "risk_flags": [],
        "final_answer": "",
        "report_markdown": "",
        "filename": filename,
    }
    result = compiled_graph.invoke(initial)
    return result


def run_risk_report(doc_id: str, filename: str) -> AgentState:
    """
    Execute a full-document risk scan and generate a Markdown report.
    Uses a broad retrieval query to surface risky clauses across the entire doc.

    Args:
        doc_id:   UUID string of the target document.
        filename: Original filename used in the report header.

    Returns:
        Final AgentState with risk_flags and report_markdown populated.
    """
    # Broad query designed to surface a wide range of risky clauses
    broad_query = (
        "Identify all liability clauses, indemnification obligations, "
        "termination conditions, penalty clauses, exclusivity terms, "
        "intellectual property assignments, warranty disclaimers, "
        "governing law provisions, and any one-sided or unusual obligations."
    )

    # First run risk_node to collect flags
    initial: AgentState = {
        "query": broad_query,
        "doc_id": doc_id,
        "query_type": "risk_flagging",
        "retrieved_chunks": [],
        "citations": [],
        "risk_flags": [],
        "final_answer": "",
        "report_markdown": "",
        "filename": filename,
    }

    # Manually invoke nodes in sequence for the report flow
    state = retrieval_node(initial)
    state = risk_node(state)
    state = report_node(state)

    return state