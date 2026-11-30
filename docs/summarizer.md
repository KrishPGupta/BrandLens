# How the summaries work

Every dashboard page opens with a short plain-English briefing. The design goal is that a reader who
cannot read charts still gets the right message, and that nothing in it can be invented.

## The pipeline

1. **Facts.** `src/insights/facts.py` reads the stored results for one brand and builds a small dictionary: drift, bot effect, top SHAP words, model scores. Every number the summary can use comes from here.
2. **Verified draft.** `template_summary()` writes a headline, summary, key points, watch-outs and next steps from the facts using fixed rules. Its numbers and directions of change are correct by construction.
3. **Optional rewrite.** If a local model (Ollama, llama3.2:3b) or an API key is available, the model is asked to rewrite the draft in friendlier words. It does not analyse the data. Its output is constrained to a JSON schema.
4. **Checks.** The rewrite is accepted only if:
   - every percentage, decimal or large number it quotes exists in the facts that belong to that page (a Models summary cannot borrow numbers from a brand's drift; a change between two stored numbers is allowed),
   - it keeps at least two of the draft's key figures, so it cannot stay vague, and
   - it does not flip the direction of a change: if a clause reuses a figure from the draft, it must keep the same rose/fell or higher/lower, and
   - it does not add drama the draft lacks: words such as significant, sharp or slight are rejected unless the draft uses them.

   One sentence is never rewritten by the model: the effect of removing the bots (what the negative share reads with and without them). Models mix up whether "lower" describes the bots or their removal, so the rules write that sentence, hide its figures from the model, reject any model sentence that ties bots to a change in sentiment, and append it unchanged.
5. **Fallback.** If there is no model, the call fails, or a check rejects the text, the rule-based draft is shown with a one-line reason.
6. **Cache.** Accepted summaries are cached in memory per brand, page and data state. Failed AI attempts are not cached.

## What the reader sees

The panel is labelled "Rule-based summary" or "Written by AI" with the model name. A toggle shows the exact data used. Copy and Regenerate buttons are provided.

## Why this design

- Language models are good at wording and unreliable with arithmetic and trends, so the statistics stay in code and the model only handles wording.
- A local model needs no key, no quota and no internet, and no data leaves the machine. Only aggregate numbers and a few top words are used.
- A first attempt asked a small model to analyse the facts directly. It produced a vague summary that called a 21-point rise in negative posts "a slight decrease". The rewrite design and the key-figures check came from that result.

## Limits

- The checks cover invented numbers, dropped figures and reversed directions. They do not check every qualifier or which period a number belongs to. One accepted rewrite said bots made up 29.6% of posts without saying "since the alert began", which is true only for that period.
- A review of the first twelve accepted summaries found a reversed direction (a rewrite said negative sentiment would be 3.0 points higher without filtering, when it would be lower), a Models summary that quoted a brand's weekly figures, and a misleading phrase in the rule-based text itself. Those findings produced the direction check, the per-page facts and clearer wording in the draft. A second review then found a rewrite saying that removing the bots lowered the negative share, when it raised it. Both versions used the word "lower", so a word-level check could not catch it; the bot-effect sentence is now written by the rules and the model never sees its figures. The same review showed a model calling a small, unflagged change "significant", which produced the tone check.
- Word lists come from a small SHAP sample.
- A 3-billion-parameter model reads plainer than a large hosted one and sometimes fails the checks; the rule-based text covers those cases.
- On the demo dataset all figures are synthetic, and the summaries say so.

## Configuration

`insights:` in `config/config.yaml` sets the provider (auto, ollama or anthropic), the local model name and the Anthropic model. In auto mode a running local model is used first, then an Anthropic key, then the rule-based writer.
