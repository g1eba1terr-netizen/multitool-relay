[CmdletBinding(SupportsShouldProcess,ConfirmImpact='Medium')]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('\Av(?:0|[1-9][0-9]{0,4})\.(?:0|[1-9][0-9]{0,4})\.(?:0|[1-9][0-9]{0,4})(?:-beta\.[1-9][0-9]{0,4})?\z')][string]$Tag,
    [Parameter(Mandatory=$true)][string]$NotesFile
)
$ErrorActionPreference='Stop'
$repoName='g1eba1terr-netizen/multitool-relay'
$notes=(Resolve-Path -LiteralPath $NotesFile).Path
$repo=Split-Path -Parent $PSScriptRoot
function Invoke-Checked([string]$Program,[string[]]$Arguments){
    & $Program @Arguments
    if($LASTEXITCODE -ne 0){throw "$Program failed (exit $LASTEXITCODE)."}
}
Push-Location -LiteralPath $repo
try{
    if(!(Test-Path -LiteralPath $notes -PathType Leaf)){throw 'Specify a Markdown release notes file.'}
    if(!$PSCmdlet.ShouldProcess("$repoName $Tag",'Build, test, sign and publish Windows update')){return}

    $remote=(Invoke-Checked 'git.exe' @('remote','get-url','origin')|Out-String).Trim()
    if($remote -cnotin @("https://github.com/$repoName.git","git@github.com:$repoName.git")){throw 'Wrong origin repository.'}
    if(@(Invoke-Checked 'git.exe' @('status','--porcelain','--untracked-files=no')).Count){throw 'Commit tracked changes before building.'}
    Invoke-Checked 'git.exe' @('ls-files','--error-unmatch','installer/Setup.cs','installer/Update.cs','installer/update-public-key.xml','installer/package.py','widget.ps1','installer/test-update.py') | Out-Null
    $head=(Invoke-Checked 'git.exe' @('rev-parse','HEAD')|Out-String).Trim()
    $line=(Invoke-Checked 'git.exe' @('ls-remote','--heads','origin','refs/heads/main')|Out-String).Trim()
    if(($line -split '\s+')[0] -cne $head){throw 'Push the exact tested commit to main before publishing.'}
    $existing=Invoke-Checked 'git.exe' @('ls-remote','--tags','origin',"refs/tags/$Tag")
    if($existing){throw 'A remote tag already exists. Never replace a published update.'}
    $dist=Join-Path (Join-Path $PSScriptRoot 'dist') $Tag
    if(Test-Path -LiteralPath $dist){throw 'Release output already exists. Inspect it before trying again.'}

    Invoke-Checked 'powershell.exe' @('-NoProfile','-File',(Join-Path $PSScriptRoot 'build.ps1'),'-OutputDirectory',$dist)
    $exe=Join-Path $dist 'MultiTool-Relay-Setup.exe'
    Invoke-Checked 'powershell.exe' @('-NoProfile','-STA','-File',(Join-Path $PSScriptRoot 'test-package.ps1'),'-Executable',$exe)
    Invoke-Checked 'python.exe' @('-B',(Join-Path $repo 'test_widget.py'))
    Invoke-Checked 'python.exe' @('-B',(Join-Path $PSScriptRoot 'test-update.py'))
    Invoke-Checked 'python.exe' @('-I','-B',(Join-Path $PSScriptRoot 'test-click-update.py'))
    Invoke-Checked 'powershell.exe' @('-NoProfile','-File',(Join-Path $PSScriptRoot 'sign-update.ps1'),'-Executable',$exe,'-Tag',$Tag)
    if(@(Invoke-Checked 'git.exe' @('status','--porcelain','--untracked-files=no')).Count -or
       (Invoke-Checked 'git.exe' @('rev-parse','HEAD')|Out-String).Trim() -cne $head){throw 'Checkout changed during build.'}

    $files=@($exe, (Join-Path $dist 'relay-update.json'), (Join-Path $dist 'relay-update.json.sig'), "$exe.sha256")
    $sha=(Get-FileHash -LiteralPath $exe).Hash
    $argsList=@('release','create',$Tag)+$files+@('--repo',$repoName,'--target',$head,'--draft','--title',('MultiTool Relay '+$Tag.Substring(1)),'--notes-file',$notes)
    if($Tag.Contains('-beta.')){$argsList+='--prerelease'}
    Invoke-Checked 'gh.exe' $argsList
    $draft=Invoke-Checked 'gh.exe' @('release','view',$Tag,'--repo',$repoName,'--json','isDraft,assets,targetCommitish')|ConvertFrom-Json
    if(!$draft.isDraft -or $draft.targetCommitish -cne $head -or @($draft.assets).Count -ne $files.Count){
        throw 'GitHub draft does not match the build. It was not published.'
    }
    foreach($f in $files){
        $asset=@($draft.assets|Where-Object name -CEQ ([IO.Path]::GetFileName($f)))
        if($asset.Count -ne 1 -or $asset[0].digest -ine ('sha256:'+(Get-FileHash -LiteralPath $f).Hash)){
            throw 'GitHub asset digest did not match. The draft was not published.'
        }
    }
    Invoke-Checked 'gh.exe' @('release','edit',$Tag,'--repo',$repoName,'--draft=false')
    $remoteTag=Invoke-Checked 'git.exe' @('ls-remote','--tags','origin',"refs/tags/$Tag")|Out-String
    if(($remoteTag.Trim() -split '\s+')[0] -cne $head){throw 'Remote tag mismatch after publication. Investigate immediately.'}
    "Published $Tag, SHA-256 $sha"
}finally{Pop-Location}