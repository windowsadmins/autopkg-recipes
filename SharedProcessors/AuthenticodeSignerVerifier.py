#!/usr/bin/env python
"""See docstring for AuthenticodeSignerVerifier class"""

import json
import os
import subprocess

from autopkglib import Processor, ProcessorError

__all__ = ["AuthenticodeSignerVerifier"]

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sig = Get-AuthenticodeSignature -LiteralPath $env:AUTHENTICODE_PATH
$org = @()
if ($sig.SignerCertificate) {
    $org = @($sig.SignerCertificate.SubjectName.Decode('UseNewLines') -split "`r?`n" |
        Where-Object { $_ -like 'O=*' } |
        ForEach-Object { ($_.Substring(2) -replace '^"(.*)"$', '$1') -replace '""', '"' })
}
@{ status = [string]$sig.Status; organizations = $org } | ConvertTo-Json -Compress
"""


class AuthenticodeSignerVerifier(Processor):
    """Fails unless a Windows installer has a valid Authenticode signature from
    the expected organization. A valid signature alone only says that somebody
    signed the file, so the signer is checked too. Needs Windows."""

    description = __doc__
    input_variables = {
        "input_path": {
            "required": True,
            "description": "The .exe or .msi to verify.",
        },
        "expected_organization": {
            "required": True,
            "description": (
                "The organization (O=) in the signing certificate's subject, "
                "matched exactly."
            ),
        },
        "DISABLE_CODE_SIGNATURE_VERIFICATION": {
            "required": False,
            "description": "Set to a non-empty value to skip the check.",
        },
    }
    output_variables = {}

    def main(self):
        if self.env.get("DISABLE_CODE_SIGNATURE_VERIFICATION"):
            self.output("Authenticode verification disabled for this recipe run.")
            return

        path = os.path.abspath(self.env["input_path"])
        expected = self.env["expected_organization"]
        powershell = os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"),
            r"System32\WindowsPowerShell\v1.0\powershell.exe",
        )
        # A PSModulePath inherited from PowerShell 7 stops Windows PowerShell
        # from loading the module that reads signatures.
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        env["AUTHENTICODE_PATH"] = path
        try:
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
                env=env,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
            signature = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.CalledProcessError) as err:
            detail = getattr(err, "stderr", None) or err
            raise ProcessorError(f"Could not read the signature of {path}: {detail}")

        organizations = signature["organizations"]
        if signature["status"] != "Valid":
            raise ProcessorError(
                f"Authenticode signature of {path} is {signature['status']}, not Valid."
            )
        if organizations != [expected]:
            raise ProcessorError(
                f"{path} is signed by {organizations}, expected '{expected}'."
            )
        self.output(f"Signature is valid and from '{expected}'.")


if __name__ == "__main__":
    PROCESSOR = AuthenticodeSignerVerifier()
    PROCESSOR.execute_shell()
