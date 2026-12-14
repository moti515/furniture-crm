/**
 * Motia Furniture CRM — структура бази (Master_Шаблон_скрипт).
 *
 * Єдине джерело правди про структуру аркушів Orders і Contacts.
 * setupCRMStructure() застосовує її до активної таблиці (еталона),
 * syncStructureForSpreadsheet(spreadsheet) — до будь-якої робочої бази.
 *
 * ВАЖЛИВО: порядок колонок Orders зафіксований — на нього зав'язані
 * формули (зокрема статус у M) і зовнішні інтеграції. Нові колонки
 * додавати тільки в кінець.
 *
 * Правила системи:
 * - редагування полів тільки через застосунок Streamlit, таблиця — сховище;
 * - випадаючих списків статусів у таблиці НЕМАЄ;
 * - «Поточний статус» (колонка M): заголовок M1 текстом, формула в M2.
 */

// Захист від випадкового перезапису еталона з даними.
// Ставте true тільки свідомо, після резервної копії.
const FORCE_REBUILD_TEMPLATE = false;

const ORDERS_HEADERS = [
  "ID Замовлення", "Архів", "Час створення", "Час останнього редагування",
  "Замовник / Представник", "Країна", "Місто / Ort", "Назва об'єкта", "Адреса",
  "Назва замовлення", "Суть/Зміст замовлення", "Пов'язані замовлення", "Поточний статус", "Тип замовлення",
  "Прорахунок вартості (комент)", "Поточні витрати (комент)", "Отримані кошти (комент)",
  "Замірник", "Дизайнер", "Конструктор", "Виробник", "Монтажник", "Інші пов'язані особи",
  "Заміри статус", "Заміри коментар", "Дизайн статус", "Дизайн коментар",
  "Конструктив статус", "Конструктив коментар", "КП / специфікація статус", "КП коментар",
  "Виробництво статус", "Виробництво коментар", "Доставка статус", "Доставка коментар",
  "Монтаж статус", "Монтаж коментар", "Звіт / відгук статус", "Звіт / відгук коментар",
  "Історія змін замовлення", "Папка на Диску"
];

const CONTACTS_HEADERS = [
  "ID Контакту",            // 0
  "ПІБ / Назва",            // 1
  "Роль / Категорія",       // 2
  "Телефон(и)",             // 3
  "Email(и)",               // 4
  "Нік Telegram",           // 5
  "Компанія",               // 6
  "Тип (Фіз./Юр.)",         // 7
  "Адреса / Місто",         // 8
  "Коментар",               // 9
  "Історія змін контакту"   // 10
];

// Старі назви колонок -> канонічні: синхронізація переносить дані
// зі старих заголовків під нові, а не губить їх.
const HEADER_ALIASES = {
  "Замовник/Представник": "Замовник / Представник",
  "Місто/Ort": "Місто / Ort",
  "Заміри (статус)": "Заміри статус", "Заміри (коментар)": "Заміри коментар",
  "Дизайн (статус)": "Дизайн статус", "Дизайн (коментар)": "Дизайн коментар",
  "Конструктив (статус)": "Конструктив статус", "Конструктив (коментар)": "Конструктив коментар",
  "КП/специфікація (статус)": "КП / специфікація статус", "КП (коментар)": "КП коментар",
  "Виробництво (статус)": "Виробництво статус", "Виробництво (коментар)": "Виробництво коментар",
  "Доставка (статус)": "Доставка статус", "Доставка (коментар)": "Доставка коментар",
  "Монтаж (статус)": "Монтаж статус", "Монтаж (коментар)": "Монтаж коментар",
  "Звіт/відгук (статус)": "Звіт / відгук статус", "Звіт/відгук (коментар)": "Звіт / відгук коментар",
  "ПІБ/Назва": "ПІБ / Назва",
  "Роль/Категорія": "Роль / Категорія",
  "Email": "Email(и)",
  "Місто/Країна": "Адреса / Місто",
  "Нотатки": "Коментар"
};

const DATES_LOG_HEADERS = [
  'ID Запису', 'ID Замовлення', 'Дата та час', 'Тип події',
  'Назва/Опис дати', 'Коментар', 'Автор', 'Виконано'
];

const SHEET_STRUCTURES = {
  Orders: ORDERS_HEADERS,
  Contacts: CONTACTS_HEADERS,
  Dates_Log: DATES_LOG_HEADERS
};

/**
 * Формула поточного статусу для M2 (розливається вниз по колонці M).
 * Заголовок M1 — звичайний текст, формула в M2 розливається вниз.
 * Роздільники — крапки з комою (локаль таблиць uk_UA): з комами
 * Sheets показує #ERROR!. Показує до двох етапів, «Архівне замовлення»
 * для архівних і «Нове замовлення», коли жоден етап не заповнений.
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
 * Колонку M Orders не пишемо: там формула з M2.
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
    oldHeaders.forEach((h, i) => { const key = HEADER_ALIASES[h] || h; if (key && !(key in oldIndex)) oldIndex[key] = i; });

    const dataRows = values.slice(1)
      .filter(row => row.some(cell => String(cell).trim() !== ''))
      .map(row => headers.map(h => {
        if (sheetName === 'Orders' && h === 'Поточний статус') return '';
        const i = oldIndex[h];
        return i === undefined ? '' : row[i];
      }));

    sheet.clear();
    // Перевірки даних прибираємо з усього аркуша: метод є у Range, не у Sheet.
    sheet.getRange(1, 1, sheet.getMaxRows(), sheet.getMaxColumns())
      .clearDataValidations();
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
      // Жодна колонка Orders не розтягує рядки: текст обрізається на межі
      // комірки, повний запис видно у формі застосунку.
      sheet.getRange(1, 1, sheet.getMaxRows(), headers.length)
        .setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP)
        .setVerticalAlignment('top');
      headers.forEach((header, idx) => {
        if (header === 'Історія змін замовлення') {
          sheet.setColumnWidth(idx + 1, 320);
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
