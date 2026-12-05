# Windows "Uygulama Denetimi" (Smart App Control) SQLAlchemy'nin derlenmis .pyd uzantilarini engelliyorsa
# calistir. Sadece bu projenin venv'indeki dosyalari siler; SQLAlchemy duz-Python (.py) surume duser.
# Kullanim:  .\scripts\fix_sqlalchemy_pyd.ps1
$dir = Join-Path $PSScriptRoot "..\venv\Lib\site-packages\sqlalchemy"
Get-ChildItem -Path $dir -Recurse -Filter *.pyd | Remove-Item -Verbose
