"""Conservative checks for internally contradictory reported ratio statistics.

This does not validate the paper or choose which statistic is correct. It only
identifies a discrepancy requiring a source-grounded explanation.
"""
import re

NUMBER=r'[-+]?\d*\.?\d+'
RATIO=re.compile(r'(?:\bOR\b|\bodds ratio(?: of)?|\bRR\b|\bHR\b)\s*[=:]?\s*('+NUMBER+r').{0,45}?95\s*%\s*CI\s*[:=]?\s*('+NUMBER+r')\s*[-–~]\s*('+NUMBER+r').{0,25}?\bP\s*([=<>≤≥])\s*('+NUMBER+r')',re.I)

def statistical_conflicts(text):
    issues=[]
    for match in RATIO.finditer(text):
        estimate,low,high,operator,p=match.groups()
        estimate,low,high,p=map(float,(estimate,low,high,p))
        if low>high or not low<=estimate<=high:
            issues.append('Reported ratio estimate and confidence-interval bounds are inconsistent; check the original table or figure.')
        excludes_null=high<1 or low>1
        p_nonsignificant=(operator=='=' and p>.05) or (operator in ('>','≥') and p>=.05)
        p_significant=(operator=='=' and p<.05) or (operator in ('<','≤') and p<=.05)
        if (excludes_null and p_nonsignificant) or (low<1<high and p_significant):
            issues.append('Reported 95% confidence interval and P value give conflicting significance conclusions; retain the discrepancy and verify the source, test and adjustment rather than choosing one statistic.')
    return issues
