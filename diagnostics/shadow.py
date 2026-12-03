"""Shadow comparisons: baseline remains the generic parser even after promotion."""
from collector import generic_detail_metadata
from adapters.kakaostyle import parse_detail

def style_shadow(r,j,s):
    return parse_detail(r,j,s)|{'old_status':generic_detail_metadata(r,j,s)['detail_status']}

def reference_metrics(expected,found):
    # Never infer exhaustive recall or precision from a non-exhaustive indexed sample.
    expected=set(expected);found=set(found);hits=expected&found
    return {'expected':len(expected),'found':len(hits),'missing':sorted(expected-found),
            'sample_recall':len(hits)/len(expected) if expected else None,'overall_recall':None}

from diagnostics.finance_shadow import shinhansec_shadow

def candidate_shadow(r,j,s):
    if s['id']=='kakaostyle':return style_shadow(r,j,s)
    if s['id']=='shinhansec':return shinhansec_shadow(r,j,s)
    if s['id']=='lg':return lg_shadow(r,j,s)
    if s['id'] in ('autoever','oliveyoung','mobility'):return greeting_shadow(r,j,s)
    return None

from diagnostics.lg_shadow import lg_shadow

from diagnostics.greeting_shadow import greeting_shadow
