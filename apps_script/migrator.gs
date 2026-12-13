/**
 * MotiaFurnitureCRM — синхронізація структури всіх баз із Master_Config.
 * Запуск вручну: syncAllDatabasesWithMaster().
 * Дані не чіпаємо по суті: syncStructureForSpreadsheet переносить значення
 * за назвами колонок і ставить формулу «Поточного статусу» в M2.
 */

function findSpreadsheetByName(name) {
  const files = DriveApp.getFilesByName(name);
  while (files.hasNext()) {
    const file = files.next();
    if (file.getMimeType() === MimeType.GOOGLE_SHEETS) {
      return SpreadsheetApp.openById(file.getId());
    }
  }
  throw new Error('Не знайдено таблицю: ' + name);
}

function syncAllDatabasesWithMaster() {
  const master = findSpreadsheetByName('Master_Config');
  const sheet = master.getSheets()[0];
  const values = sheet.getDataRange().getValues();
  const headers = values[0].map(h => String(h).trim());
  // Фактичний заголовок у Master_Config — «ID бази»
  // (раніше скрипт шукав «ID бази даних» і синхронізація падала).
  const idCol = headers.indexOf('ID бази');
  if (idCol === -1) {
    throw new Error('У Master_Config немає колонки «ID бази». Заголовки: ' + headers.join(', '));
  }

  const ids = [...new Set(
    values.slice(1).map(r => String(r[idCol]).trim()).filter(Boolean)
  )];
  Logger.log('Баз до синхронізації: %s', ids.length);

  ids.forEach(id => {
    const db = SpreadsheetApp.openById(id);
    Logger.log('Синхронізую базу: %s (%s)', db.getName(), id);
    syncStructureForSpreadsheet(db);
  });
  Logger.log('Готово. Синхронізовано баз: %s', ids.length);
}

/** Тільки формула поточного статусу у всіх базах, без структури. */
function syncFormulas() {
  const master = findSpreadsheetByName('Master_Config');
  const values = master.getSheets()[0].getDataRange().getValues();
  const headers = values[0].map(h => String(h).trim());
  const idCol = headers.indexOf('ID бази');
  if (idCol === -1) throw new Error('У Master_Config немає колонки «ID бази»');

  [...new Set(values.slice(1).map(r => String(r[idCol]).trim()).filter(Boolean))]
    .forEach(id => {
      const orders = SpreadsheetApp.openById(id).getSheetByName('Orders');
      if (orders) {
        orders.getRange('M1').setValue('Поточний статус');
        orders.getRange(2, 13, orders.getMaxRows() - 1, 1).clearContent();
        orders.getRange('M2').setFormulaLocal(currentStatusFormula());
      }
    });
}
