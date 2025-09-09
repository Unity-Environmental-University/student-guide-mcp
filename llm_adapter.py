import os
import json
from typing import Any, Dict, Tuple, List


def _provider():
    try:
        from reflection_mcp.provider import load_env, detect_provider, get_completion  # type: ignore
        env = load_env()
        prov = detect_provider(env)
        return env, prov, get_completion
    except Exception:
        return None, None, None


def llm_enabled() -> bool:
    use = os.environ.get('GUIDE_USE_LLM', '').strip().lower() in ('1', 'true', 'yes')
    if not use:
        return False
    _, prov, _ = _provider()
    return bool(prov)


def _call_llm(messages: List[Dict[str, str]], max_tokens: int = 600) -> str:
    env, prov, get_completion = _provider()
    if not prov or not get_completion:
        raise RuntimeError('LLM provider unavailable')
    return get_completion(env, prov, messages, max_tokens=max_tokens)


def generate_ui(context: Dict[str, Any], state: Dict[str, Any], feedback: str = "") -> Dict[str, Any]:
    """Ask LLM to produce a tailored coaching UI spec given context and current state.
    Returns a dict with keys: step, prompt, fields[], checklist[], next_label, feedback.
    """
    system = (
        "You are a writing guide that scaffolds thinking without drafting content. "
        "Never write prose for the student. Only produce structured prompts, checklists, and micro-actions. "
        "Always ground prompts in the student's intent and excerpt, and keep responses concise. "
        "Output STRICT JSON matching the schema: {step, prompt, fields:[{name,type,label?}], checklist:[string], next_label, feedback}."
    )
    user = json.dumps({
        "context": {
            "intent": context.get('intent'),
            "excerpt": context.get('excerpt'),
            "rubric_keywords": context.get('rubric_keywords', [])
        },
        "state": state,
        "feedback": feedback
    }, ensure_ascii=False)
    try:
        text = _call_llm([
            {"role": "system", "content": system},
            {"role": "user", "content": f"Produce UI for next coaching step as JSON. Input: {user}"},
        ], max_tokens=500)
        ui = json.loads(text)
        # minimal validation
        if not isinstance(ui, dict) or 'prompt' not in ui or 'step' not in ui:
            raise ValueError('invalid ui')
        return ui
    except Exception:
        # Fallback to caller's heuristic if LLM fails
        return {"step": state.get('step','intent'), "prompt": "", "fields": [], "checklist": [], "next_label": "Next", "feedback": feedback}


def evaluate_input(context: Dict[str, Any], step: str, user_input: Dict[str, Any]) -> Tuple[bool, str]:
    system = (
        "You validate student inputs for an argument-building exercise. "
        "Return STRICT JSON: {ok: boolean, feedback: string}. "
        "Never rewrite or draft content; only comment on structure (specificity, completeness, length)."
    )
    user = json.dumps({
        "step": step,
        "input": user_input,
        "intent": context.get('intent'),
        "excerpt": context.get('excerpt'),
        "rubric_keywords": context.get('rubric_keywords', [])
    }, ensure_ascii=False)
    try:
        text = _call_llm([
            {"role": "system", "content": system},
            {"role": "user", "content": f"Validate the input and return JSON. Input: {user}"},
        ], max_tokens=200)
        obj = json.loads(text)
        ok = bool(obj.get('ok', False))
        fb = str(obj.get('feedback', ''))
        return ok, fb
    except Exception:
        return False, ''


def llm_plan(context: Dict[str, Any], state: Dict[str, Any]) -> List[Dict[str, Any]]:
    system = (
        "Produce a concrete improvement plan without drafting content. "
        "Return STRICT JSON: {actions: [{title, why, instructions, verify, artifact, timebox_min}...]}. "
        "Actions must be small (10–20m), structural, and verifiable."
    )
    user = json.dumps({
        "intent": context.get('intent'),
        "excerpt": context.get('excerpt'),
        "rubric_keywords": context.get('rubric_keywords', []),
        "coaching_data": state.get('data', {})
    }, ensure_ascii=False)
    try:
        text = _call_llm([
            {"role": "system", "content": system},
            {"role": "user", "content": f"Generate plan actions JSON. Input: {user}"},
        ], max_tokens=500)
        obj = json.loads(text)
        actions = obj.get('actions') or []
        if not isinstance(actions, list) or not actions:
            raise ValueError('no actions')
        return actions
    except Exception:
        return []


def llm_structured_extract(context: Dict[str, Any], text: str) -> Dict[str, Any]:
    system = (
        "Extract a structured snapshot of the student’s argument from provided text. "
        "Do NOT draft or rewrite; only extract what is present or reasonable candidates. "
        "Return STRICT JSON with keys: {claim, reasons: [string], evidence_candidates: [{reason, types: [string]}], potential_warrant, counterpoints: [string], uncertainties: [string], confidence: 'low|medium|high'}."
    )
    user = json.dumps({
        "intent": context.get('intent'),
        "rubric_keywords": context.get('rubric_keywords', []),
        "text": text
    }, ensure_ascii=False)
    try:
        text_out = _call_llm([
            {"role": "system", "content": system},
            {"role": "user", "content": f"Extract as JSON. Input: {user}"},
        ], max_tokens=600)
        obj = json.loads(text_out)
        if not isinstance(obj, dict) or 'reasons' not in obj:
            raise ValueError('invalid extract')
        return obj
    except Exception:
        return {}
