"""LangSmith / LangChain run tree export to the internal model.

The public run shape (``langsmith.schemas.Run``, also what the LangChain
tracer emits): ``id``, ``name``, ``run_type`` (chain, llm, tool, retriever,
prompt, parser), ``inputs``, ``outputs``, ``start_time``, ``end_time``,
``error``, ``child_runs``, ``extra``, and token counts either at the top level
(``prompt_tokens``, ``completion_tokens``) or under
``outputs.llm_output.token_usage``.

The tree is flattened depth first. ``llm`` runs become model calls, ``tool``
runs become a tool call plus its result, ``chain`` runs are containers and are
skipped unless they carry an error with no children (then they are error
steps). The task is the root run's input.
"""

from __future__ import annotations

from typing import Any

from ..model import Run, Step, parse_time_ms, text_of
from .common import files_from_tool, first_user_text, renumber, stable_id, to_int


def looks_like(doc: Any) -> bool:
    root = doc[0] if isinstance(doc, list) and doc else doc
    return (
        isinstance(root, dict) and "run_type" in root and ("inputs" in root or "child_runs" in root)
    )


def _walk(run: dict[str, Any], out: list[dict[str, Any]]) -> None:
    out.append(run)
    for child in run.get("child_runs") or []:
        if isinstance(child, dict):
            _walk(child, out)


def _tokens(run: dict[str, Any]) -> tuple[int, int]:
    pin = to_int(run.get("prompt_tokens"))
    pout = to_int(run.get("completion_tokens"))
    if pin or pout:
        return pin, pout
    usage = ((run.get("outputs") or {}).get("llm_output") or {}).get("token_usage") or {}
    if not usage:
        usage = ((run.get("outputs") or {}).get("usage_metadata")) or {}
    return (
        to_int(usage.get("prompt_tokens", usage.get("input_tokens"))),
        to_int(usage.get("completion_tokens", usage.get("output_tokens"))),
    )


def _llm_output(outputs: Any) -> Any:
    if not isinstance(outputs, dict):
        return outputs
    gens = outputs.get("generations")
    if isinstance(gens, list) and gens:
        flat = gens[0] if isinstance(gens[0], list) else gens
        texts = [g.get("text") for g in flat if isinstance(g, dict) and g.get("text")]
        if texts:
            return "\n".join(texts)
    return outputs.get("output", outputs.get("text", outputs))


def _task_of(root: dict[str, Any]) -> str:
    inputs = root.get("inputs") or {}
    if isinstance(inputs, dict):
        for k in ("input", "question", "task", "query", "prompt"):
            if isinstance(inputs.get(k), str):
                return inputs[k]
        if "messages" in inputs:
            t = first_user_text(inputs["messages"])
            if t:
                return t
        return text_of(inputs)[:2000]
    return text_of(inputs)[:2000]


def convert(doc: Any, *, name: str | None = None) -> Run:
    roots = doc if isinstance(doc, list) else [doc]
    flat: list[dict[str, Any]] = []
    for r in roots:
        _walk(r, flat)
    root = roots[0]
    steps: list[Step] = []
    for run in flat:
        rt = run.get("run_type")
        start = parse_time_ms(run.get("start_time"))
        end = parse_time_ms(run.get("end_time")) or start
        err = run.get("error")
        extra = {"run_id": run.get("id"), "parent_run_id": run.get("parent_run_id")}
        if rt == "llm":
            tin, tout = _tokens(run)
            steps.append(
                Step(
                    index=0,
                    kind="model_call",
                    name=str(
                        ((run.get("extra") or {}).get("invocation_params") or {}).get("model")
                        or ((run.get("extra") or {}).get("metadata") or {}).get("ls_model_name")
                        or run.get("name")
                    ),
                    started_at=start,
                    ended_at=end,
                    status="error" if err else "ok",
                    input=run.get("inputs"),
                    output=_llm_output(run.get("outputs")),
                    tokens_in=tin,
                    tokens_out=tout,
                    error=str(err) if err else None,
                    attributes=extra,
                )
            )
        elif rt == "tool":
            tool = str(run.get("name"))
            args = run.get("inputs")
            if isinstance(args, dict) and set(args) == {"input"}:
                args = args["input"]
            result = run.get("outputs")
            if isinstance(result, dict) and set(result) == {"output"}:
                result = result["output"]
            call = Step(
                index=0,
                kind="tool_call",
                name=tool,
                started_at=start,
                ended_at=end,
                input=args,
                attributes=extra,
            )
            call.files = files_from_tool(tool, args, result)
            steps.append(call)
            steps.append(
                Step(
                    index=0,
                    kind="tool_result",
                    name=tool,
                    started_at=end,
                    ended_at=end,
                    status="error" if err else "ok",
                    output=result,
                    error=str(err) if err else None,
                    attributes=extra,
                )
            )
        elif err and not run.get("child_runs"):
            steps.append(
                Step(
                    index=0,
                    kind="error",
                    name=str(run.get("name") or rt or "error"),
                    started_at=start,
                    ended_at=end,
                    status="error",
                    error=str(err),
                    attributes=extra,
                )
            )
    renumber(steps)
    run_id = str(root.get("id") or stable_id("langsmith", [s.to_dict() for s in steps]))
    return Run(
        id=run_id,
        name=name or str(root.get("name") or run_id),
        task=_task_of(root),
        source_format="langsmith",
        steps=steps,
        metadata={"root_run_type": root.get("run_type"), "session_id": root.get("session_id")},
    )
