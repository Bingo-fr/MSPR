<#
.SYNOPSIS
    Préparation de DC01 (Windows Server — 192.168.10.10) pour la maquette MSPR NTL-SysToolbox.
.DESCRIPTION
    Vérifie les rôles AD DS / DNS, active WinRM (port 5985), configure le pare-feu Windows
    sur le sous-réseau du siège (192.168.10.0/24) et valide l'écoute des services.
    À exécuter dans une console PowerShell en tant qu'Administrateur sur DC01.
#>

[CmdletBinding()]
param(
    [string]$AllowedSubnet = "192.168.10.0/24"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Write-Host "[1/4] Vérification des services Active Directory et DNS..." -ForegroundColor Cyan
foreach ($svc in @("NTDS", "DNS", "Netlogon", "Kdc")) {
    $status = Get-Service -Name $svc -ErrorAction SilentlyContinue
    if ($null -eq $status) {
        Write-Warning "Service $svc non installé (promouvoir DC01 en contrôleur de domaine si non fait)."
    } else {
        Write-Host ("  - {0,-10} : {1}" -f $svc, $status.Status)
    }
}

Write-Host "[2/4] Activation et sécurisation de WinRM (PowerShell Remoting)..." -ForegroundColor Cyan
Enable-PSRemoting -Force -SkipNetworkProfileCheck
Set-Item -Path WSMan:\localhost\Service\AllowUnencrypted -Value $true
Set-Item -Path WSMan:\localhost\Service\Auth\Basic -Value $false
Set-Item -Path WSMan:\localhost\Service\Auth\Kerberos -Value $true
Set-Item -Path WSMan:\localhost\Service\Auth\Negotiate -Value $true
Restart-Service WinRM

Write-Host "[3/4] Ouverture restreinte du port TCP 5985 pour le réseau du siège ($AllowedSubnet)..." -ForegroundColor Cyan
$ruleName = "NTL-SysToolbox-WinRM-HTTP"
if (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue) {
    Remove-NetFirewallRule -DisplayName $ruleName
}
New-NetFirewallRule `
    -DisplayName $ruleName `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort 5985 `
    -RemoteAddress $AllowedSubnet `
    -Action Allow `
    -Profile Any | Out-Null

Write-Host "[4/4] Auto-vérification des ports en écoute (53, 88, 389, 445, 5985)..." -ForegroundColor Cyan
$ports = @(53, 88, 389, 445, 5985)
$listening = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty LocalPort -Unique
foreach ($p in $ports) {
    if ($listening -contains $p) {
        Write-Host "  [OK] Port TCP $p en écoute" -ForegroundColor Green
    } else {
        Write-Warning "  [KO] Port TCP $p non détecté en écoute"
    }
}

Write-Host "`n[OK] Configuration WinRM sur DC01 terminée. Note production : basculer sur WinRM HTTPS (5986) avec certificat PKI interne." -ForegroundColor Green
