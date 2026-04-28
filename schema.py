from pydantic import BaseModel, Field


class Rule(BaseModel):
    """A specific guideline, fact, or regulation."""

    rule_type: str = Field(
        description="Categorize the rule as: 'Strict Standard', 'Quantitative Target', 'Ecological Concept', or 'Monitoring Requirement'."
    )
    plain_english_summary: str = Field(
        description="A plain-English explanation of the specific rule or fact. Strip away dense legalese so laypeople and managers can easily understand it."
    )
    citation: str = Field(
        description="The exact page citation, formatted exactly as [[Forest_Plan.pdf#page=X]]"
    )


class Relationship(BaseModel):
    """Details the connection between two entities."""

    target_entity: str = Field(
        description="The name of the related entity, formatted as an Obsidian link (e.g., [[Target Entity Name]])."
    )
    connection_context: str = Field(
        description="A brief explanation of WHY and HOW these two concepts are connected based on the ecosystem management approach."
    )


class ForestEntity(BaseModel):
    """A distinct concept, physical area, or resource managed by the plan."""

    entity_name: str = Field(description="The capitalized name of the entity.")
    category: str = Field(
        description="The type of entity (e.g., 'Physical Zone', 'Wildlife', 'Tribal Policy', 'Vegetation/Seral Cluster', 'Disturbance')."
    )
    associated_zones: list[str] = Field(
        description="A list of the specific landscapes (e.g., 'Jocko Landscape') or Fire Regimes (e.g., 'Nonlethal Fire Regime') where this entity or rule applies."
    )
    tribal_cultural_significance: str = Field(
        description="Explanation of the entity's importance to the Salish, Kootenai, and Pend d'Oreille people (e.g., traditional food, medicine, spiritual importance), or 'None explicitly stated'."
    )
    executive_summary: str = Field(
        description="A 2-3 sentence high-level overview of what this entity is and why it matters to the overall forest ecosystem."
    )
    rules: list[Rule] = Field(
        description="A list of specific rules, targets, and citations governing this entity."
    )
    relationships: list[Relationship] = Field(
        description="A list of detailed connections this entity has to other concepts, disturbances, or species in the plan."
    )


class KnowledgeGraphExtraction(BaseModel):
    """The master payload returned by the LLM for a given batch of text."""

    scratchpad: str = Field(
        description="Use this space to think through the text. Map out the entities, find the correct page numbers, and draft the relationships BEFORE creating the entities list. Keep it under 600 words."
    )
    entities: list[ForestEntity]
