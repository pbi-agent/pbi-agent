# A small Windows Forms program for the live tests. It reports what it hears of.
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
function Report($name, $value) {
    $line = @{ event = $name; value = "$value" } | ConvertTo-Json -Compress
    [Console]::Out.WriteLine($line)
    [Console]::Out.Flush()
}
function Add-Control($parent, $kind, $name, $top) {
    $control = New-Object "System.Windows.Forms.$kind"
    $control.AccessibleName = $name
    $control.SetBounds(20, $top, 200, 30)
    $parent.Controls.Add($control)
    $control
}
$form = New-Object System.Windows.Forms.Form -Property @{
    Text = 'pbi-agent live form'; Width = 480; Height = 360
}
$menu = New-Object System.Windows.Forms.MenuStrip
$tools = $menu.Items.Add('Tools')
$ask = $tools.DropDownItems.Add('Ask')
$form.Controls.Add($menu)

$notes = Add-Control $form 'TextBox' 'Notes' 40
$notes.Multiline = $true
$notes.Height = 60
$notes.Add_TextChanged({ Report 'notes' $notes.Text })
$short = Add-Control $form 'TextBox' 'Short' 110
$short.MaxLength = 3
$color = Add-Control $form 'ComboBox' 'Color' 150
$color.DropDownStyle = 'DropDownList'
[void]$color.Items.AddRange(@('Red', 'Green', 'Blue'))
$color.Add_SelectedIndexChanged({ Report 'color' $color.Text })
# Not "Open", which the file dialog has too: both windows are searched.
$start = Add-Control $form 'Button' 'Start' 190
$start.Text = 'Start'
$link = Add-Control $form 'LinkLabel' 'Link' 230
$link.Text = 'Help me'

$fruit = Add-Control $form 'ListBox' 'Fruit' 40
$fruit.SetBounds(240, 40, 200, 60)
[void]$fruit.Items.AddRange((1..30 | ForEach-Object { "Fruit $_" }))
$fruit.Add_SelectedIndexChanged({ Report 'fruit' $fruit.Text })
$pages = Add-Control $form 'TabControl' 'Pages' 110
$pages.SetBounds(240, 110, 200, 60)
foreach ($name in 'First', 'Second') { $pages.TabPages.Add($name) }
$pages.Add_SelectedIndexChanged({ Report 'page' $pages.SelectedTab.Text })
$pick = Add-Control $form 'Button' 'Pick' 270
$pick.Text = 'Pick'
$pick.Add_Click({
    $files = New-Object System.Windows.Forms.OpenFileDialog
    $files.CheckFileExists = $false
    [void]$files.ShowDialog($form)
    Report 'picked' ([IO.Path]::GetFileName($files.FileName))
})
$large = Add-Control $form 'Button' 'Large' 190
$large.SetBounds(240, 190, 200, 30)
$large.Text = 'Large'
$large.Add_Click({
    $dialog = New-Object System.Windows.Forms.Form -Property @{
        Text = 'pbi-agent large dialog'; Width = 700; Height = 640
    }
    $last = Add-Control $dialog 'TextBox' 'Last' 560
    $last.Add_TextChanged({ Report 'last' $last.Text })
    [void]$dialog.ShowDialog($form)
})

$askName = {
    $dialog = New-Object System.Windows.Forms.Form -Property @{
        Text = 'pbi-agent live dialog'; Width = 300; Height = 180
    }
    $nickname = Add-Control $dialog 'TextBox' 'Nickname' 20
    $confirm = Add-Control $dialog 'Button' 'Confirm' 60
    $confirm.Text = 'Confirm'
    $confirm.DialogResult = 'OK'
    [void]$dialog.ShowDialog($form)
    Report 'closed' $nickname.Text
}
$start.Add_Click($askName)
$ask.Add_Click($askName)
$link.Add_LinkClicked($askName)
$form.Add_Shown({ Report 'ready' '' })
[void]$form.ShowDialog()
