$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
[Console]::InputEncoding=[Text.UTF8Encoding]::new()
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Result($op,$type){$task=$method.MakeGenericMethod($type).Invoke($null,@($op));$task.Wait();$task.Result}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('ko'))
while($line=[Console]::ReadLine()) {
 $bitmap=$null; $stream=$null
 try {
  if(!$engine){throw 'Korean Windows OCR unavailable'}
  $file=Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($line)) ([Windows.Storage.StorageFile])
  $stream=Result ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder=Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap=Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $recognized=Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $rows=@(foreach($row in $recognized.Lines){
   $words=@(foreach($word in $row.Words){$box=$word.BoundingRect;@{text=$word.Text;box=@($box.X,$box.Y,($box.X+$box.Width),($box.Y+$box.Height))}})
   @{text=$row.Text;words=$words}
  })
  [Console]::WriteLine((ConvertTo-Json -InputObject @{rows=$rows;angle=$recognized.TextAngle} -Depth 7 -Compress))
 } catch { [Console]::WriteLine((ConvertTo-Json -InputObject @{error=$_.Exception.Message} -Compress)) }
 finally {if($bitmap){$bitmap.Dispose()};if($stream){$stream.Dispose()}}
}
