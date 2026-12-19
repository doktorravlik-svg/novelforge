@echo off
chcp 65001 >nul
setlocal

set /p TARGET_LANG="Введите код нового языка (например, pl, en, de): "
if "%TARGET_LANG%"=="" (
    echo Ошибка: код языка не может быть пустым.
    pause
    exit /b 1
)

:: Укажите правильные пути относительно места запуска батника
set "TEMPLATE_PATH=web\vendor\uk.umd.js"
set "TARGET_PATH=web\vendor\%TARGET_LANG%.umd.js"
set "MANIFEST_PATH=web\vendor\vendor-manifest.json"
set "HTML_PATH=web\index.html"

if not exist "%TEMPLATE_PATH%" (
    echo.
    echo [ОШИБКА] Не найден файл шаблона: %cd%\%TEMPLATE_PATH%
    echo Убедитесь, что батник лежит в корневой папке проекта!
    pause
    exit /b 1
)

echo.
echo [1/3] Создаю %TARGET_PATH%...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop'; " ^
  "$content = [System.IO.File]::ReadAllText($env:TEMPLATE_PATH, [System.Text.Encoding]::UTF8); " ^
  "$content = $content.Replace('\"uk\"', '\"' + $env:TARGET_LANG + '\"').Replace('''uk''', '''' + $env:TARGET_LANG + ''''); " ^
  "[System.IO.File]::WriteAllText($env:TARGET_PATH, $content, [System.Text.UTF8Encoding]::new($false)); " ^
  "Write-Host '      Файл успешно создан.'"
if errorlevel 1 goto :error

echo [2/3] Считаю SHA256 и обновляю %MANIFEST_PATH%...
if exist "%MANIFEST_PATH%" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ErrorActionPreference = 'Stop'; " ^
      "$hash = (Get-FileHash $env:TARGET_PATH -Algorithm SHA256).Hash.ToLower(); " ^
      "$jsonText = [System.IO.File]::ReadAllText($env:MANIFEST_PATH, [System.Text.Encoding]::UTF8); " ^
      "$json = $jsonText | ConvertFrom-Json; " ^
      "$key = 'vendor/' + $env:TARGET_LANG + '.umd.js'; " ^
      "$json | Add-Member -NotePropertyName $key -NotePropertyValue $hash -Force; " ^
      "$out = $json | ConvertTo-Json -Depth 10; " ^
      "[System.IO.File]::WriteAllText($env:MANIFEST_PATH, $out, [System.Text.UTF8Encoding]::new($false)); " ^
      "Write-Host ('      Хеш добавлен: ' + $hash)"
    if errorlevel 1 goto :error
) else (
    echo       [Пропуск] Файл %MANIFEST_PATH% не найден.
)

echo [3/3] Подключаю скрипт в %HTML_PATH%...
if exist "%HTML_PATH%" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ErrorActionPreference = 'Stop'; " ^
      "$html = [System.IO.File]::ReadAllText($env:HTML_PATH, [System.Text.Encoding]::UTF8); " ^
      "$tag = '<script src=\"/vendor/' + $env:TARGET_LANG + '.umd.js\"></script>'; " ^
      "if ($html -notmatch [regex]::Escape($tag)) { " ^
      "    $target = '<script src=\"/vendor/uk.umd.js\"></script>'; " ^
      "    if ($html.Contains($target)) { " ^
      "        $html = $html.Replace($target, $target + \"`r`n    \" + $tag); " ^
      "        [System.IO.File]::WriteAllText($env:HTML_PATH, $html, [System.Text.UTF8Encoding]::new($false)); " ^
      "        Write-Host '      Тег <script> успешно добавлен.'; " ^
      "    } else { Write-Host '      [Внимание] Тег uk.umd.js не найден в HTML, добавьте вручную.'; } " ^
      "} else { Write-Host '      Уже подключено в HTML.'; }"
    if errorlevel 1 goto :error
) else (
    echo       [Пропуск] Файл %HTML_PATH% не найден.
)

echo.
echo ========================================================
echo ГОТОВО! Осталось сделать 4 шага вручную:
echo ========================================================
echo 1. Переведите строки внутри файла: %TARGET_PATH%
echo 2. Добавьте в _STATIC_FILES файла web.py:
echo    "/vendor/%TARGET_LANG%.umd.js": ("vendor/%TARGET_LANG%.umd.js", "text/javascript; charset=utf-8"),
echo 3. В app.js поменяйте lang: "uk" на lang: "%TARGET_LANG%" в initEditor()
echo 4. В web\index.html добавьте в <select id="cfgEditorLang">:
echo    <option value="%TARGET_LANG%">Название языка</option>
echo    (app.js toolbarLangFor() динамически читает предлагаемые языки редактора из #cfgEditorLang)
echo ========================================================
pause
exit /b 0

:error
echo.
echo [КРИТИЧЕСКАЯ ОШИБКА] Выполнение прервано. Текст ошибки выше.
pause
exit /b 1
