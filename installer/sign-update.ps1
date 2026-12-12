<#
Creates or uses the separate Relay release key. Never commit the private key.
Run under the Windows account that owns the release key.
#>
[CmdletBinding(DefaultParameterSetName='Sign')]
param(
    [Parameter(Mandatory=$true,ParameterSetName='Init')][switch]$InitializeKey,
    [Parameter(Mandatory=$true,ParameterSetName='Sign')][string]$Executable,
    [Parameter(Mandatory=$true,ParameterSetName='Sign')][ValidatePattern('\Av(?:0|[1-9][0-9]{0,4})\.(?:0|[1-9][0-9]{0,4})\.(?:0|[1-9][0-9]{0,4})(?:-beta\.[1-9][0-9]{0,4})?\z')][string]$Tag,
    [Parameter(ParameterSetName='Sign')][string]$OutputDirectory
)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Security
$utf8=[Text.UTF8Encoding]::new($false)
$keyDir=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'MultiToolRelayPublisher'
$secretPath=Join-Path $keyDir 'release-private-key.dpapi'
$publicPath=Join-Path $PSScriptRoot 'update-public-key.xml'
$oid=[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256')
$publisherEntropy=$utf8.GetBytes('MultiTool Relay release key v1')
$csp=[Security.Cryptography.CspParameters]::new(24)
$csp.Flags=[Security.Cryptography.CspProviderFlags]::CreateEphemeralKey
$rsa=[Security.Cryptography.RSACryptoServiceProvider]::new(3072,$csp)
$rsa.PersistKeyInCsp=$false
function SaveNewFile([string]$Path,[byte[]]$Bytes){
    $f=[IO.File]::Open($Path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try{$f.Write($Bytes,0,$Bytes.Length)}finally{$f.Dispose()}
}
try{
    if($InitializeKey){
        if((Test-Path -LiteralPath $secretPath) -or (Test-Path -LiteralPath $publicPath)){
            throw 'A signing key or public pin already exists. Do not replace it: clients trust the existing pin.'
        }
        [IO.Directory]::CreateDirectory($keyDir)|Out-Null
        if(([IO.File]::GetAttributes($keyDir) -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'Publisher key directory is a reparse point.'}
        $key=$rsa.ExportCspBlob($true)
        try{$encrypted=[Security.Cryptography.ProtectedData]::Protect($key,$publisherEntropy,[Security.Cryptography.DataProtectionScope]::CurrentUser)}
        finally{[Array]::Clear($key,0,$key.Length)}
        SaveNewFile $secretPath $encrypted
        SaveNewFile $publicPath ($utf8.GetBytes($rsa.ToXmlString($false) + [Environment]::NewLine))
        Write-Output 'Created the local protected release key and the public verification pin.'
        return
    }
    if(!(Test-Path -LiteralPath $secretPath -PathType Leaf) -or !(Test-Path -LiteralPath $publicPath -PathType Leaf)){
        throw 'Release signing key/pin unavailable. Do not initialize a replacement for an existing update channel.'
    }
    $ex=Get-Item -LiteralPath $Executable
    if($ex.Name -cne 'MultiTool-Relay-Setup.exe' -or $ex.PSIsContainer -or $ex.Length -lt 1 -or $ex.Length -gt 134217728 -or ($ex.Attributes -band [IO.FileAttributes]::ReparsePoint)){
        throw 'Unexpected installer name, type or size.'
    }
    if($ex.VersionInfo.ProductName -cne 'MultiTool Relay' -or $ex.VersionInfo.ProductVersion -cne $Tag.Substring(1)){
        throw 'EXE product/version does not match the requested release tag.'
    }
    $key=[Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($secretPath),$publisherEntropy,[Security.Cryptography.DataProtectionScope]::CurrentUser)
    try{$rsa.ImportCspBlob($key)}finally{[Array]::Clear($key,0,$key.Length)}
    if($rsa.KeySize -ne 3072 -or $rsa.ToXmlString($false) -cne [IO.File]::ReadAllText($publicPath).Trim()){
        throw 'The protected private key does not match the repository public pin.'
    }
    if(!$OutputDirectory){$OutputDirectory=$ex.DirectoryName}
    $out=[IO.Path]::GetFullPath($OutputDirectory)
    [IO.Directory]::CreateDirectory($out)|Out-Null
    $metaPath=Join-Path $out 'relay-update.json'
    $sigPath=Join-Path $out 'relay-update.json.sig'
    if((Test-Path -LiteralPath $metaPath) -or (Test-Path -LiteralPath $sigPath)){throw 'Use a fresh output directory for each signing operation.'}
    $bytes=[IO.File]::Open($ex.FullName,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try{
        if($bytes.Length -ne $ex.Length){throw 'Installer size changed.'}
        $sha=[Security.Cryptography.SHA256]::Create()
        try{$digest=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
        $data=[ordered]@{schema=1;product='multitool-relay';tag=$Tag;asset='MultiTool-Relay-Setup.exe';size=$bytes.Length;sha256=$digest}
        $manifest=$utf8.GetBytes(($data|ConvertTo-Json -Compress)+"`n")
        $sig=$rsa.SignData($manifest,$oid)
        if($sig.Length -ne 384 -or !$rsa.VerifyData($manifest,$oid,$sig)){throw 'Signature self-check failed.'}
        SaveNewFile $metaPath $manifest
        SaveNewFile $sigPath $sig
    }finally{$bytes.Dispose()}
    Write-Output "Signed $Tag ($digest)"
}finally{$rsa.Dispose()}
