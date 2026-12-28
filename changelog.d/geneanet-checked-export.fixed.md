The Geneanet export refuses damaged records or verdicts instead of printing a partial CSV, and warns clearly when a gzip dump is truncated.
A structured extract with no record id is still exported without a verdict; a verdict with no id is attributed to no extract, and a row marked both structured and masked is refused.
