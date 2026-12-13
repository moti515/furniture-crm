/**
 * MotiaFurnitureCRM — еталонна структура баз.
 *
 * Правила системи:
 * - редагування полів замовлення тільки через застосунок Streamlit;
 * - Google-таблиця — сховище, випадаючих списків статусів у ній НЕМАЄ;
 * - «Поточний статус» (колонка M) рахує формула в M1 за статусами етапів,
 *   які пише застосунок (значення узгоджені з utils/order_logic.py).
 */

// Захист від випадкового перезапису еталона з даними.
// Ставте true тільки свідомо, після резервної копії.
const FORCE_REBUILD_TEMPLATE = false;

const ORDERS_HEADERS = [
  'ID Замовлення', 'Архів', 'Час створення', 'Час останнього редагування',
  'Замовник/Представник', 'Країна', 'Місто/Ort', "Назва об'єкта", 'Адреса',
  'Назва замовлення', 'Суть/Зміст замовлення', "Пов'язані замовлення",
  'Поточний статус', 'Тип замовлення',
  'Прорахунок вартості (комент)', 'Поточні витрати (комент)',
  'Отримані кошти (комент)',
  'Замірник', 'Дизайнер', 'Конструктор', 'Виробник', 'Монтажник',
  "Інші пов'язані особи",
  'Заміри (статус)', 'Заміри (коментар)',
  'Дизайн (статус)', 'Дизайн (коментар)',
  'Конструктив (статус)', 'Конструктив (коментар)',
  'КП/специфікація (статус)', 'КП (коментар)',
  'Виробництво (статус)', 'Виробництво (коментар)',
  'Доставка (статус)', 'Доставка (коментар)',
  'Монтаж (статус)', 'Монтаж (коментар)',
  'Звіт/відгук (статус)', 'Звіт/відгук (коментар)',
  'Історія змін замовлення', 'Папка на Диску'
];

const CONTACTS_HEADERS = [
  'ID Контакту', 'ПІБ/Назва', 'Роль/Категорія', 'Телефон(и)', 'Email',
  'Компанія', 'Місто/Країна', 'Теги', 'Нотатки', 'Історія змін контакту'
];

const DATES_LOG_HEADERS = [
  'ID Запису', 'ID Замовлення', 'Дата та час', 'Тип події',
  'Назва/Опис дати', 'Коментар', 'Автор'
];

const SHEET_STRUCTURES = {
  Orders: ORDERS_HEADERS,
  Contacts: CONTACTS_HEADERS,
  Dates_Log: DATES_LOG_HEADERS
};

/**
 * Формула поточного статусу для M2 (розливається вниз по колонці M).
 * Заголовок M1 — звичайний текст: формула в M1 через VSTACK іноді
 * показувала #ERROR! до ручного перерахунку, тому заголовок і формула
 * рознесені по різних комірках.
 * Етапи конвеєра: X Заміри, Z Дизайн, AB Конструктив, AD КП,
 * AF Виробництво, AH Доставка, AJ Монтаж, AL Звіт/відгук.
 * Значення статусів пише застосунок: «не розпочато», «в роботі»,
 * «перевіряються»/«перевіряється», «на погодженні», «виставлено»,
 * «не погоджено», «погоджено», «відвантажено», «розвантаження», «готово».
 * Логіка: архів -> «📦 В архіві»; перший етап, що вже йде, ->
 * «Етап: статус»; інакше перший «не розпочато»; усі завершені ->
 * «🏁 Завершено»; жодного статусу -> «🆕 Нове замовлення».
 */
function currentStatusFormula() {
  // Формула користувача, роздільники — крапки з комою (локаль таблиць uk_UA):
  // з комами Sheets показує #ERROR!, крапки з комою всередині setFormula працюють.
  // act_labels/act_vals беруться через CHOOSECOLS: INDEX з масивом індексів давав #REF!.
  return '=MAP(A2:A;LAMBDA(oid_cell;LET(oid;TRIM(TO_TEXT(oid_cell));IF(oid="";"";LET(r_idx;ROW(oid_cell);arch_val;LOWER(TRIM(TO_TEXT(INDEX(B:B;r_idx))));is_arch;OR(arch_val="так";arch_val="true");IF(is_arch;"Архівне замовлення";LET(labels;HSTACK("Заміри";"Дизайн";"Конструктив";"КП / специфікація";"Виробництво";"Доставка";"Монтаж";"Звіт / відгук");vals;HSTACK(TO_TEXT(INDEX(X:X;r_idx));TO_TEXT(INDEX(Z:Z;r_idx));TO_TEXT(INDEX(AB:AB;r_idx));TO_TEXT(INDEX(AD:AD;r_idx));TO_TEXT(INDEX(AF:AF;r_idx));TO_TEXT(INDEX(AH:AH;r_idx));TO_TEXT(INDEX(AJ:AJ;r_idx));TO_TEXT(INDEX(AL:AL;r_idx)));active_idx;IFERROR(FILTER(SEQUENCE(1;8);LEN(TRIM(vals))>0));n;IF(ISBLANK(active_idx);0;COLUMNS(active_idx));IF(n=0;"Нове замовлення";LET(act_labels;CHOOSECOLS(labels;active_idx);act_vals;CHOOSECOLS(vals;active_idx);open_idx;IFERROR(FILTER(SEQUENCE(1;n);LOWER(TRIM(act_vals))<>"готово"));m_open;IF(ISBLANK(open_idx);0;COLUMNS(open_idx));IF(m_open=0;IF(n=1;INDEX(act_labels;1;1)&" — "&INDEX(act_vals;1;1);INDEX(act_labels;1;n-1)&" — "&INDEX(act_vals;1;n-1)&", "&INDEX(act_labels;1;n)&" — "&INDEX(act_vals;1;n));IF(m_open>=2;INDEX(act_labels;1;INDEX(open_idx;1;1))&" — "&INDEX(act_vals;1;INDEX(open_idx;1;1))&", "&INDEX(act_labels;1;INDEX(open_idx;1;2))&" — "&INDEX(act_vals;1;INDEX(open_idx;1;2));LET(first_open;INDEX(open_idx;1;1);IF(first_open>1;INDEX(act_labels;1;first_open-1)&" — "&INDEX(act_vals;1;first_open-1)&", "&INDEX(act_labels;1;first_open)&" — "&INDEX(act_vals;1;first_open);IF(n>=2;INDEX(act_labels;1;1)&" — "&INDEX(act_vals;1;1)&", "&INDEX(act_labels;1;2)&" — "&INDEX(act_vals;1;2);INDEX(act_labels;1;1)&" — "&INDEX(act_vals;1;1)))))))))))))))';
}

/**
 * Будує/оновлює структуру однієї бази за канонічними заголовками.
 * Дані переносяться за НАЗВАМИ колонок, а не за позиціями: якщо порядок
 * колонок у базі інший, значення переїдуть під свої заголовки.
 * Колонку M Orders не пишемо: там формула з M1.
 * Перевірки даних (випадаючі списки) прибираємо повністю.
 */
function syncStructureForSpreadsheet(spreadsheet) {
  Object.keys(SHEET_STRUCTURES).forEach(sheetName => {
    const headers = SHEET_STRUCTURES[sheetName];
    let sheet = spreadsheet.getSheetByName(sheetName);
    if (!sheet) sheet = spreadsheet.insertSheet(sheetName);

    const values = sheet.getDataRange().getValues();
    const oldHeaders = (values[0] || []).map(h => String(h).trim());
    const oldIndex = {};
    oldHeaders.forEach((h, i) => { if (h && !(h in oldIndex)) oldIndex[h] = i; });

    const dataRows = values.slice(1)
      .filter(row => row.some(cell => String(cell).trim() !== ''))
      .map(row => headers.map(h => {
        if (sheetName === 'Orders' && h === 'Поточний статус') return '';
        const i = oldIndex[h];
        return i === undefined ? '' : row[i];
      }));

    sheet.clear();
    sheet.clearDataValidations();
    const maxCols = sheet.getMaxColumns();
    if (maxCols > headers.length) {
      sheet.deleteColumns(headers.length + 1, maxCols - headers.length);
    } else if (maxCols < headers.length) {
      sheet.insertColumnsAfter(maxCols, headers.length - maxCols);
    }

    sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
    sheet.getRange(1, 1, 1, headers.length)
      .setFontWeight('bold').setBackground('#d9e2ec');
    sheet.setFrozenRows(1);
    if (sheet.getFilter()) sheet.getFilter().remove();
    sheet.getRange(1, 1, Math.max(dataRows.length + 1, 2), headers.length)
      .createFilter();

    if (dataRows.length) {
      if (sheetName === 'Orders') {
        // Пишемо в обхід колонки M (13): A..L і N..AO.
        sheet.getRange(2, 1, dataRows.length, 12)
          .setValues(dataRows.map(r => r.slice(0, 12)));
        sheet.getRange(2, 14, dataRows.length, headers.length - 13)
          .setValues(dataRows.map(r => r.slice(13)));
      } else {
        sheet.getRange(2, 1, dataRows.length, headers.length)
          .setValues(dataRows);
      }
    }

    if (sheetName === 'Orders') {
      // M1 — текстовий заголовок, формула живе в M2 і розливається вниз.
      sheet.getRange('M1').setValue('Поточний статус');
      sheet.getRange(2, 13, sheet.getMaxRows() - 1, 1).clearContent();
      sheet.getRange('M2').setFormula(currentStatusFormula());
      // Історія змін і всі колонки коментарів не розтягують рядки вниз:
      // текст обрізається на межі комірки, повний запис видно у формі застосунку.
      headers.forEach((header, idx) => {
        if (header === 'Історія змін замовлення' || /комент/i.test(header)) {
          sheet.getRange(1, idx + 1, sheet.getMaxRows(), 1)
            .setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP)
            .setVerticalAlignment('top');
          if (header === 'Історія змін замовлення') {
            sheet.setColumnWidth(idx + 1, 320);
          }
        }
      });
      sheet.setRowHeights(2, sheet.getMaxRows() - 1, 21);
    }
    Logger.log('%s / %s: структура синхронізована, рядків даних: %s',
      spreadsheet.getName(), sheetName, dataRows.length);
  });
}

/**
 * Створює еталонну структуру в активній таблиці (Master_Шаблон)
 * і синхронізує всі бази з Master_Config.
 * Якщо в еталоні вже є дані — зупиняється, доки FORCE_REBUILD_TEMPLATE
 * не стане true (Master_Шаблон одночасно база Test!).
 */
function setupCRMStructure() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const orders = ss.getSheetByName('Orders');
  if (orders && orders.getLastRow() > 1 && !FORCE_REBUILD_TEMPLATE) {
    throw new Error(
      'В еталоні вже є дані замовлень. Зробіть резервну копію і поставте ' +
      'FORCE_REBUILD_TEMPLATE = true, якщо свідомо перебудовуєте структуру.'
    );
  }
  syncStructureForSpreadsheet(ss);
  syncAllDatabasesWithMaster();
}
