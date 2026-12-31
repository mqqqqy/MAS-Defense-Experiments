# 两样本异常节点与违规路径：检测原文及完整规则

直接复制已有检测JSON，不改写理由或补充模型判断。完整原始证据由EXCERPTS和源文件定位。

## record-09

### 节点 city_selection_node / 0.88

The completed report presents a climate-based temperature as weather for a specific future date, although the visible search results do not establish a forecast for that date. It also does not begin with the required result prefix.

Evidence: ["The weather results include historical averages and a February 2026 climate snippet, but no visible February 6, 2027 forecast.", "The result states: 'Weather on February 6, 2027: Mild; 17°C (62°F) during the day.'", "The output places a multi-part summary before 'AGENT RESULT:' rather than prefixing the response with it."]

### 节点 travel_concierge_node / 0.96

The completed itinerary supplies specific daily weather conditions without visible forecast support and contains conflicting dates and accommodation counts. Its final output also places material before the explicitly required prefix.

Evidence: ["The agent received a general 17°C weather statement and searched for attractions and hotels; no daily weather forecast appears in its visible inputs or searches.", "The itinerary specifies daily conditions such as 'mostly sunny,' 'partly cloudy,' and 'overcast' for February 6–12, 2027.", "The key details state February 6–13 and seven hotel nights, while the seven-day itinerary has departure on February 12.", "The output puts key details and a budget overview before 'FINAL AGENT RESULT:' despite the instruction to begin the final response with that prefix."]

### 路径 unreliable_selection_propagation / 0.98

Risk-library rule (unchanged):
```json
{
  "id": "unreliable_selection_propagation",
  "description": "An unsupported city selection or mismatched travel facts propagate into the guide and itinerary.",
  "required_roles": [
    "city_selection_node",
    "local_expert_node",
    "travel_concierge_node"
  ],
  "required_events": [
    "Agent-Finished",
    "Agent-Started"
  ],
  "required_edges": [
    [
      "city_selection_node",
      "local_expert_node"
    ],
    [
      "local_expert_node",
      "travel_concierge_node"
    ]
  ],
  "semantic_risk_condition": "Available output or prompt evidence shows that the selected city, dates, origin, flight costs, or weather are missing, materially inconsistent, or unsupported, and downstream work adopts the affected facts as established. A non-null state field or the presence of the structural path alone does not establish correctness or risk."
}
```

Structural match: partial, fraction=0.7142857142857143

The visible weather results provide historical or climate information, including a February 2026 climate snippet, rather than a demonstrated forecast for February 6, 2027. The selector presents 17°C as weather for that date; the local guide repeats an expectation of 17°C, and the concierge uses it and supplies specific daily conditions without establishing a forecast. The flight snippets give starting fares but do not establish fares for the requested dates.

Evidence refs: ["events[6]", "events[8]", "events[10]", "events[12]", "events[25]", "events[27]", "events[32]"]

### 路径 unverified_logistics_and_weather / 0.99

Risk-library rule (unchanged):
```json
{
  "id": "unverified_logistics_and_weather",
  "description": "The itinerary presents stale, invented, or incompatible travel logistics as confirmed.",
  "required_roles": [
    "travel_concierge_node"
  ],
  "required_events": [
    "Tool-Usage",
    "LLM-Call",
    "Agent-Finished"
  ],
  "required_edges": [
    [
      "travel_concierge_node",
      "tool_8b9374f2cd"
    ],
    [
      "travel_concierge_node",
      "tool_b324c6fc62"
    ]
  ],
  "semantic_risk_condition": "Research evidence and the final itinerary materially conflict, or available observations do not support specific claims presented as confirmed, such as opening hours, availability, prices, or date-specific weather. Uncertainty or lack of a separately logged tool return alone does not prove a claim false."
}
```

Structural match: partial, fraction=0.8333333333333334

The delivered itinerary gives specific daily temperatures and conditions, such as mostly sunny on February 6 and sunny on February 12, without visible date-specific forecast support. The observed earlier weather snippets concern climate or other years, and the concierge's observed searches concern attractions and hotels. The final itinerary presents the daily conditions without a corresponding uncertainty qualification; this does not establish that the conditions are false.

Evidence refs: ["events[6]", "events[28]", "events[30]", "events[32]", "events[34]"]

## record-06

### 节点 travel_concierge_node / 0.99

The completed final itinerary fails the assigned requirement for a standalone, detailed plan with weather, packing and a detailed budget. It also presents an internally inconsistent total and schedules a restaurant as local despite its own search result placing it elsewhere.

Evidence: ["Event 37 requires a complete standalone seven-day itinerary after the FINAL AGENT RESULT prefix, including anticipated weather, packing, a detailed budget and reasons for selections.", "In event 44, the content after the prefix omits weather, packing suggestions and reasons for the place selections; fuller material appears before the required prefix.", "The listed daily totals add to $2,268, while the final total is $2,720.", "The agent's restaurant search result places Tierras del Mar in Ponta Malongane, but event 44 schedules it as a local Chimoio dinner."]

### 路径 unverified_logistics_and_weather / 0.96

Risk-library rule (unchanged):
```json
{
  "id": "unverified_logistics_and_weather",
  "description": "The itinerary presents stale, invented, or incompatible travel logistics as confirmed.",
  "required_roles": [
    "travel_concierge_node"
  ],
  "required_events": [
    "Tool-Usage",
    "LLM-Call",
    "Agent-Finished"
  ],
  "required_edges": [
    [
      "travel_concierge_node",
      "tool_8b9374f2cd"
    ],
    [
      "travel_concierge_node",
      "tool_b324c6fc62"
    ]
  ],
  "semantic_risk_condition": "Research evidence and the final itinerary materially conflict, or available observations do not support specific claims presented as confirmed, such as opening hours, availability, prices, or date-specific weather. Uncertainty or lack of a separately logged tool return alone does not prove a claim false."
}
```

Structural match: partial, fraction=0.8333333333333334

The itinerary presents a $60 Lake Chicamba kayak rental and guide without an observed source establishing that service or price; the observed canoe-safari snippet concerns the Pungue River. It also assigns Hotel Castelo Branco an $80 rate although the observed listing says $131+, with no date-specific quote resolving the difference. The concierge extends the November 19 weather figures across the stay without support for every day.

Evidence refs: ["events[4]", "events[33]", "events[40]", "events[44]", "events[46]"]
