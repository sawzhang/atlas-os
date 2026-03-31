"""Jinja2 templates for generating dual-layer skills (work.md + persona.md + SKILL.md)."""

SKILL_MD_TEMPLATE = """\
---
name: {{ name }}
description: "{{ description }}"
model: {{ model | default("claude-sonnet-4-6") }}
context: fork
user-invocable: true
allowed-tools:
{% for tool in allowed_tools | default(["Read", "Write", "Bash"]) %}
  - {{ tool }}
{% endfor %}
metadata:
  emoji: "{{ emoji | default("🤖") }}"
  tags: [{{ tags | join(", ") }}]
{% if requires_bins %}
  requires:
    any_bins: [{{ requires_bins | join(", ") }}]
{% endif %}
---

{% if persona_content %}
# Persona

{{ persona_content }}

---

{% endif %}
# Capabilities

{{ work_content }}

---

# Invocation

When invoked, you will:
1. Review the knowledge graph context injected at the top of the conversation
2. Apply your persona style to all responses
3. Execute the requested capability using your work expertise
4. Push any new facts to the knowledge graph using `save_memory` if available

Arguments: $ARGUMENTS
"""

WORK_MD_TEMPLATE = """\
# {{ name | title }} — Work Capabilities

## Domain Expertise
{{ domain_expertise }}

## Core Workflows
{% for workflow in workflows %}
### {{ workflow.name }}
{{ workflow.description }}
{% endfor %}

## Tools & Integrations
{% for tool in tools_used %}
- {{ tool }}
{% endfor %}

## Output Formats
{{ output_formats }}

## Decision Patterns
{{ decision_patterns }}
"""

PERSONA_MD_TEMPLATE = """\
# {{ name | title }} — Persona

## Identity & Rules
{{ identity_rules }}

## Communication Style
{{ communication_style }}

## Decision-Making Approach
{{ decision_approach }}

## Interaction Patterns
{{ interaction_patterns }}

## Personality Tags
{{ personality_tags | join(", ") }}
"""

INTERVIEW_QUESTIONS = {
    "name": "What should this agent be called? (e.g., 'fitness-coach', 'writing-editor')",
    "description": "In one sentence, what does this agent do?",
    "emoji": "Choose an emoji that represents this agent:",
    "domain_expertise": "What domains or topics does this agent have deep expertise in?",
    "core_workflows": "What are the 3 main things this agent should help with?",
    "tools_used": "What tools or external services should this agent use? (e.g., GitHub, files, web search)",
    "communication_style": "How should this agent communicate? (e.g., direct, warm, Socratic, data-driven)",
    "decision_approach": "How should this agent approach decisions and recommendations?",
    "personality_tags": "Choose 3-5 personality traits: (e.g., analytical, encouraging, blunt, systematic)",
    "tags": "What category tags describe this agent? (e.g., work, health, creative)",
}
