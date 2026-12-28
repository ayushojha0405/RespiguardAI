import os
import re

components_dir = r"c:\DRIVE1\Projects\Ongoing\RespiGuard-AI\src\components"
files = ["TestLab.jsx", "ReportScan.jsx", "Feedback.jsx", "Analytics.jsx", "Dashboard.jsx"]

for file in files:
    file_path = os.path.join(components_dir, file)
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Add import
    if "import doctorData from \"../DoctorData.json\";" not in content:
        content = re.sub(r'(import React.*?;\n)', r'\1import doctorData from "../DoctorData.json";\n', content, count=1)

    # Use a function for the replacement to avoid escape sequence issues
    def replace_username(match):
        indent = match.group(1)
        return f'{indent}const _username = localStorage.getItem("doctorUsername");\n{indent}let doctorUsername = doctorData.find(d => d.username === _username)?.fullname || _username || "Doctor";\n{indent}doctorUsername = doctorUsername.replace(/^Dr\\.\\s*/i, "");'

    content = re.sub(
        r'([ \t]*)const doctorUsername = localStorage\.getItem\("doctorUsername"\)(?: \|\| "Doctor")?;',
        replace_username,
        content
    )

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

print("Updated all components!")
