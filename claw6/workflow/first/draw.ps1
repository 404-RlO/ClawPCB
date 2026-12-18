param([string]$prefix)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
$d=Get-Content -LiteralPath ($prefix+'.json') -Raw | ConvertFrom-Json
$b=[Drawing.Bitmap]::new([int]$d.width,[int]$d.height)
$g=[Drawing.Graphics]::FromImage($b)
$g.Clear([Drawing.Color]::FromArgb(13,27,39))
$g.SmoothingMode='AntiAlias'
$g.TextRenderingHint='AntiAliasGridFit'
$sf=[Drawing.StringFormat]::new()
$sf.Alignment='Center'
$sf.LineAlignment='Center'
foreach($row in $d.draw){
 $op,$hex,$x,$y,$u,$v,$w,$s=$row
 $col=[Drawing.ColorTranslator]::FromHtml('#'+$hex)
 $brush=[Drawing.SolidBrush]::new($col)
 $pen=[Drawing.Pen]::new($col,[single][Math]::Max(1.0,[double]$w))
 $pen.StartCap='Round';$pen.EndCap='Round'
 switch($op){
 'rect' {$g.FillRectangle($brush,[single]$x,[single]$v,[single]($u-$x),[single]($y-$v))}
 'box' {$g.DrawRectangle($pen,[single]$x,[single]$v,[single]($u-$x),[single]($y-$v))}
 'text' {$font=[Drawing.Font]::new('Arial',[single]$w,[Drawing.FontStyle]::Bold,[Drawing.GraphicsUnit]::Pixel)
 $g.DrawString($s,$font,[Drawing.Brushes]::Black,[single]($x-1),[single]($y-1),$sf)
 $g.DrawString($s,$font,[Drawing.Brushes]::Black,[single]($x+1),[single]($y+1),$sf)
 $g.DrawString($s,$font,$brush,[single]$x,[single]$y,$sf);$font.Dispose()}
 default {if($op -eq 'dash'){$pen.DashStyle='Dash'}
 if($x -eq $u -and $y -eq $v){$g.FillEllipse($brush,[single]($x-$w/2),[single]($y-$w/2),[single]$w,[single]$w)}
 else{$g.DrawLine($pen,[single]$x,[single]$y,[single]$u,[single]$v)}}
 }
 $brush.Dispose();$pen.Dispose()
}
$b.Save((Join-Path (Get-Location) ($prefix+'.png')),[Drawing.Imaging.ImageFormat]::Png)
$g.Dispose();$b.Dispose()

