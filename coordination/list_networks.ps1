#!/usr/bin/powershell
<#
.SYNOPSIS
List supported networks and their capabilities (based on the AMLPro registry).

.USAGE
.\list_networks.ps1

.DESCRIPTION
Outputs a simple list of networks enumerated from the registry ORDER array
and flags any that require an API key (KEY_DEPENDENT). This is a purely
local reference; no external calls are made.

.LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\list_networks.ps1
#>

# Hard‑coded registry data (mirrors backend/app/chains/registry.py ORDER + KEY_DEPENDENT)
$Order = @(
    "bitcoin", "ethereum", "tron", "bnb-smart-chain", "polygon",
    "arbitrum-one", "optimism", "avalanche-c", "base", "sonic",
    "solana", "litecoin", "bitcoin-cash", "dogecoin", "xrp-ledger",
    "cardano", "ton", "polkadot", "cosmos", "near", "stellar",
    "algorand", "monero"
)

$KeyDependent = @{
    "bnb-smart-chain" = @("history", "AMLPRO_ETHERSCAN_API_KEY")
    "sonic"             = @("history", "AMLPRO_ETHERSCAN_API_KEY")
    "polkadot"          = @("history+transaction", "AMLPRO_SUBSCAN_API_KEY")
}

Write-Host "AMLPro supported networks (local registry reference)" -ForegroundColor Cyan
Write-Host ""

foreach ($net in $Order){
    if($KeyDependent.ContainsKey($net)){
        Write-Host "$net *(key required)"
    }
    else{
        Write-Host $net
    }
}

Write-Host ""
Write-Host "Note: This list reflects the current codebase registry;"
Write-Host "any network not listed here is not currently supported."
