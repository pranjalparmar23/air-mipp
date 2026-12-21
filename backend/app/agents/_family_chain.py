"""Shared helper: the agent's chain for a given role family (Phase 9, task 3).

Some agents are built once and reused for every request (the recruiter graph is cached),
so the role family cannot be fixed when the agent is created. Instead each agent method
takes an optional `role_family` and asks `_chain_for` for the chain to run.

  - No family, `general` or an unknown family: the agent's own `self.chain`, exactly as
    before this change. Tests that replace `agent.chain` keep working.
  - A known family: the same prompt with that family's hint added, built once per family
    and kept (there are only a dozen families).

An agent using this mixin sets `_PROMPT` (the template text) and `_HINT_BEFORE` (the
anchor from its prompt module), and has `self.llm` and `self.chain` as before.
"""

from typing import Any

from langchain_core.prompts import ChatPromptTemplate

from app.llm.prompts.family_hint import family_hint, with_family_hint


class FamilyChainMixin:
    _PROMPT: str
    _HINT_BEFORE: str
    llm: Any
    chain: Any

    def _chain_for(self, role_family: str | None) -> Any:
        hint = family_hint(role_family)
        if not hint:
            return self.chain

        cache: dict[str, Any] = self.__dict__.setdefault("_family_chains", {})
        chain = cache.get(hint)
        if chain is None:
            text = with_family_hint(self._PROMPT, role_family, before=self._HINT_BEFORE)
            chain = ChatPromptTemplate.from_template(text) | self.llm
            cache[hint] = chain
        return chain
