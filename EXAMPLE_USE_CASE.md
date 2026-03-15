# Example Use Case: AI-Assisted UX Research Workflow

## Scenario
You're a UX researcher at an e-commerce company planning a usability study for a new checkout flow. You want to use Claude Desktop to help you set up and analyze the study.

---

## Conversation Flow with Claude Desktop

### 1️⃣ **Create a Study**

**You**: "Create a new UX study called 'Checkout Flow Redesign' focused on testing the new one-page checkout experience with mobile users"

**Claude** (using MCP tools):
```
Calling create_study_from_description...
```

**Result**: Study created with auto-generated structure:
- Study ID: `study-abc123`
- 3 sections created automatically:
  - Prototype testing section for the checkout flow
  - Voice interview section for post-task feedback
  - Concept testing section for alternative designs

---

### 2️⃣ **Configure Sections**

**You**: "Update the prototype section to use this Figma link: https://figma.com/file/xyz..."

**Claude**:
```
Calling get_sections(study_id="study-abc123")...
Calling update_section(
  study_id="study-abc123",
  section_id="section-001",
  figma_link="https://figma.com/file/xyz..."
)...
```

**Result**: Prototype section now linked to your Figma file

---

### 3️⃣ **Generate Interview Guide**

**You**: "Generate an interview guide for the prototype section that focuses on navigation clarity and trust signals"

**Claude**:
```
Calling generate_guide(
  study_id="study-abc123",
  section_id="section-001"
)...
```

**Result**: AI-generated interview guide created with questions like:
- "Walk me through how you would complete a purchase"
- "What stands out to you about the payment section?"
- "How confident do you feel entering your card details here?"

---

### 4️⃣ **Launch and Run Sessions**

*(Researcher shares the study link with 10 participants, who complete sessions)*

---

### 5️⃣ **Analyze Results**

**You**: "Get me the qualitative insights from this study"

**Claude**:
```
Calling get_qualitative_insights(study_id="study-abc123")...
```

**Result**: Returns structured themes:
- **Positive Findings**: "8/10 users praised the single-page layout"
- **Challenges**: "5/10 users confused by the promo code placement"
- **Key Quotes**: "'I love that I don't have to click Next multiple times'"

---

### 6️⃣ **Deep Dive with Synthesis Studio**

**You**: "Start a Synthesis Studio chat for this study and ask it: What were the top 3 friction points in the checkout flow?"

**Claude**:
```
Calling create_synthesis_chat(study_id="study-abc123")...
Calling send_synthesis_message(
  chat_id="chat-xyz",
  message="What were the top 3 friction points in the checkout flow?"
)...
```

**Result**: AI analysis response:
```
Top 3 Friction Points:

1. Promo Code Field (mentioned by 5 participants)
   - Positioned too low, users expected it near cart summary
   - 2 users abandoned trying to apply their code

2. Guest Checkout Option (4 participants)
   - Not visible enough; users thought they HAD to create account
   
3. Mobile Number Field (3 participants)
   - Unclear why it's required
   - 1 user hesitated, citing privacy concerns
```

---

### 7️⃣ **Generate Report**

**You**: "Generate the full study report"

**Claude**:
```
Calling generate_study_report(study_id="study-abc123")...
```

**Result**: Comprehensive report generated with:
- Executive summary
- Per-section insights
- Participant quotes
- Quantitative metrics (avg. completion time, task success rate)
- Actionable recommendations

---

### 8️⃣ **Export for Stakeholders**

**You**: "Share the Synthesis Studio chat so I can send it to our product team"

**Claude**:
```
Calling share_synthesis_chat(chat_id="chat-xyz")...
```

**Result**: Shareable link returned:
```
https://dev.userology.info/researcher/public/synthesis-studio/shared/abc123xyz
```

---

## Real Conversation Example

Here's what it actually looks like in Claude Desktop:

````
You: I need to create a mobile checkout usability study with 
     prototype testing and follow-up interviews

Claude: I'll create that study for you using the Userology platform.

[Calls create_study_from_description tool]

✓ Study created: "Mobile Checkout Usability Study"
  Study ID: study-7f8a9b2c
  
  The study includes:
  • Prototype Testing section - for the checkout flow
  • Voice Interview section - for post-task feedback
  
  Would you like me to:
  1. Add your prototype link to the testing section?
  2. Customize the interview guide?
  3. Configure any specific tasks?

You: Yes, add this Figma link to the prototype section:
     https://figma.com/file/abc/checkout

Claude: [Calls get_sections, then update_section]

✓ Updated prototype section with your Figma link
  
  I've also extracted the prototype screens. Your Figma file
  contains 5 checkout screens. Would you like me to generate
  an interview guide focused on any specific aspect?

You: Generate a guide focused on trust and clarity

Claude: [Calls generate_guide]

✓ Interview guide generated!
  
  The guide includes 12 questions organized into:
  • Initial impressions (3 questions)
  • Task completion walkthrough (5 questions)  
  • Trust & security perception (4 questions)
  
  Once you've run sessions, I can help you analyze the results.

[...after sessions are complete...]

You: What are the main issues users faced?

Claude: [Calls get_qualitative_insights]

Based on the qualitative analysis of 10 participant sessions:

**Top Issues:**
1. **Promo code confusion** (6/10 participants)
   - "Where do I enter my discount code?"
   
2. **Guest checkout not obvious** (4/10)
   - Users thought account creation was mandatory
   
3. **Phone number field** (3/10)
   - Unclear why it's required

**Strengths:**
• Single-page design praised by 8/10 users
• Payment security indicators well-received

Would you like me to create a detailed report or start a 
Synthesis Studio chat for deeper analysis?
````

---

## Key Benefits Demonstrated

✅ **Natural Language → Userology Actions** — No need to manually navigate the Userology UI  
✅ **Context-Aware** — Claude remembers study IDs, section IDs across the conversation  
✅ **Multi-Step Workflows** — Chain multiple tools together seamlessly  
✅ **Instant Insights** — Get analysis without leaving the chat  
✅ **Shareable Outputs** — Generate links and reports on demand
