param(
    [Parameter(Mandatory=$true)][string]$SourcePath,
    [Parameter(Mandatory=$true)][string]$DestinationPath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
public static class StudentCardCover {
    public static string Render(string input, string output) {
        using (var source = Image.FromFile(input)) {
            if (source.Width < 120 || source.Height < 120)
                throw new ArgumentException("Student portrait must be at least 120 x 120 pixels");
            using (var bitmap = new Bitmap(source.Width, source.Height, PixelFormat.Format32bppArgb))
            using (var graphics = Graphics.FromImage(bitmap))
            using (var font = new Font("Segoe UI", source.Width / 20f, FontStyle.Regular, GraphicsUnit.Pixel))
            using (var format = (StringFormat)StringFormat.GenericTypographic.Clone())
            using (var shadow = new SolidBrush(Color.FromArgb(170, 30, 25, 25)))
            using (var ink = new SolidBrush(Color.FromArgb(240, 255, 255, 255))) {
                graphics.CompositingMode = CompositingMode.SourceCopy;
                graphics.DrawImageUnscaled(source, 0, 0);
                graphics.CompositingMode = CompositingMode.SourceOver;
                graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                float margin = Math.Max(4, source.Width / 30f);
                var size = graphics.MeasureString("openkk", font, int.MaxValue, format);
                float y = source.Height - margin - size.Height;
                graphics.DrawString("openkk", font, shadow, margin, y + 1, format);
                graphics.DrawString("openkk", font, ink, margin, y, format);
                bitmap.Save(output, ImageFormat.Png);
                return "{\"width\":" + source.Width + ",\"height\":" + source.Height
                    + ",\"watermark\":\"openkk\",\"placement\":\"bottom-left\"}";
            }
        }
    }
}
'@
[StudentCardCover]::Render($SourcePath, $DestinationPath)
