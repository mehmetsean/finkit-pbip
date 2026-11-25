"""Notice text for output folders."""

NAME = "NOTICE.txt"

OWN_START = "All rights reserved by Mehmet Tuzunkan."

LICENSE_LINE = (
    OWN_START + " You may view the code and run it "
    "to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: "
    "https://www.linkedin.com/in/mstuzunkan"
)

SCOPE = (
    "This notice covers finkit-pbip, its file layout and its sample data. "
    "Data you supply stays yours."
)

DISCLAIMER = (
    "Decision support only. Not legal, tax, accounting or assurance advice. "
    "No guarantee of compliance or that the statements are correct for your "
    "business. Statements are an analysis of your ledger, not audited, reviewed "
    "or compiled financial statements."
)

SYNTHETIC = "Synthetic data."

TEXT = LICENSE_LINE + "\n" + SCOPE + "\n\n" + DISCLAIMER + "\n"

SAMPLE_TEXT = TEXT + SYNTHETIC + "\n"
