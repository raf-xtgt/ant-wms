"""AI agents for Ant WMS.

Each agent lives in its own subpackage and exposes exactly one coroutine to the
service layer. Everything else — ADK runners, sessions, prompt construction,
response parsing — stays behind that one function, so services never import ADK.

Reasoning and writing are deliberately separated. An agent's job is to produce a
*proposal*; the deterministic DataHub writes that follow a human's confirmation
belong to the service layer, which builds a raw `DataHubClient` and calls it
directly. See `documentation/agent_specifications.md` §0.
"""
