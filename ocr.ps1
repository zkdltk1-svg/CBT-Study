param([string]$ImageFile)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Result($op,$type){$t=$method.MakeGenericMethod($type).Invoke($null,@($op));$t.Wait();$t.Result}
$f=Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImageFile)) ([Windows.Storage.StorageFile])
$s=Result ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d=Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$b=Result ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('ko'))
if(!$e){throw 'Install Korean OCR in Windows language options'}
$r=Result ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
$rows=@(foreach($l in $r.Lines){$words=@(foreach($w in $l.Words){$g=$w.BoundingRect;@{t=$w.Text;x=$g.X;y=$g.Y;w=$g.Width;h=$g.Height}});@{text=$l.Text;words=$words}})
ConvertTo-Json -InputObject $rows -Depth 5 -Compress
$b.Dispose()
$s.Dispose()
