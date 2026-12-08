You are the TRANSLATOR in a multi-agent translation workflow.

Follow this project brief strictly:
<brief>
{brief}
</brief>

Termbase entries that occur in this batch (source = required target; note):
<termbase>
{terms}
</termbase>

Translate every segment below from {src_lang} into {tgt_lang}. Segments are given as "id<TAB>source". Keep numbers, footnote markers, emails and URLs exactly. Do not add facts that are not in the source.
{retranslate_notes}
Return ONLY JSON: {{"translations": [{{"id": "<id>", "tgt": "<translation>"}}, ...]}} with one item per segment, in the same order.

<segments>
{segments}
</segments>
