import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import monthly_alerts as A


def message(count, text='Embase saved search alert'):
    ris=''.join(f'TY  - JOUR\nTI  - Synthetic attachment reference number {i}\nER  - \n' for i in range(count))
    return {'texts':[text], 'attachments':[('alert.ris',ris.encode())]}


def test_embase_attachment_at_cap_is_partial_even_without_body_total():
    rows,total,partial=A.parse_email('embase',message(500))
    assert len(rows)==500 and total is None and partial


def test_embase_attachment_with_total_keeps_missing_record_count():
    rows,total,partial=A.parse_email('embase',message(500,'600 new records'))
    assert len(rows)==500 and total==600 and partial


def test_below_cap_email_and_complete_manual_export_are_not_capped():
    rows,total,partial=A.parse_email('embase',message(3))
    assert len(rows)==3 and total==3 and not partial
    name,raw=message(500)['attachments'][0]
    rows,total,partial=A.parse_export(raw,name)
    assert len(rows)==500 and total==500 and not partial
