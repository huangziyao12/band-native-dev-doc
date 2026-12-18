# 一键推到 GitHub（拿到 token 后运行）
# 用法：
#   .\push.ps1 -Token ghp_xxx -Repo band-native-dev-doc [-User 你的用户名] [-Private]
param(
  [Parameter(Mandatory=$true)][string]$Token,
  [string]$User = "",
  [Parameter(Mandatory=$true)][string]$Repo,
  [switch]$Private
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

if (-not (Test-Path "$root\.git")) {
  git init -q
  git checkout -q -b main
}

# 用 token 建仓（已存在则跳过）
$headers = @{ Authorization = "token $Token"; "User-Agent" = "band-doc-push" }
if (-not $User) {
  $me = Invoke-RestMethod -Uri "https://api.github.com/user" -Headers $headers
  $User = $me.login
}
try {
  Invoke-RestMethod -Uri "https://api.github.com/user/repos" -Method Post -Headers $headers `
    -Body (@{ name = $Repo; private = [bool]$Private; description = "小米手环 10 Pro 原生应用开发文档" } | ConvertTo-Json)
  Write-Host "已创建仓库 $User/$Repo"
} catch {
  Write-Host "仓库已存在或创建失败，继续推送：$($_.Exception.Message)"
}

git add -A
git -c user.name="$User" -c user.email="$User@users.noreply.github.com" commit -q -m "docs: 手环原生应用开发文档（架构/容器格式/ko 模块/ABI/安装器/界面/构建/AI 协作/逆向）" 2>$null
git remote remove origin 2>$null
git remote add origin "https://$User`:$Token@github.com/$User/$Repo.git"
git push -u origin main

Write-Host ""
Write-Host "完成：https://github.com/$User/$Repo"
