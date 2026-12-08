const entries = [
  ['line', 'Hat Durumu', '/'],
  ['work-orders', 'İş Emirleri', '/?tab=work-orders'],
  ['conveyor-colors', 'Kamera Kayıtları', '/?tab=conveyor-colors'],
  ['digital-twin', 'Dijital İkiz', '/?tab=digital-twin&twin=live&detail=1'],
  ['anylogic', 'AnyLogic', '/?tab=anylogic&source=anylogic&detail=1'],
  ['designer', 'Kiosk Tasarla', '/kiosk-tasarla'],
  ['oee', 'OEE', '/?tab=oee&detail=1'],
  ['stations', 'İstasyonlar', '/?tab=stations'],
  ['parameters', 'Parametreler', '/?tab=parameters'],
  ['history', 'Geçmiş ve Tanılama', '/?tab=history'],
];

export function showWorkspaceNavigation(navigation, activeTab) {
  if (!navigation.hasChildNodes()) {
    navigation.append(...entries.map(([tab, title, href]) => {
      const link = document.createElement('a');
      link.textContent = title;
      link.href = href;
      link.dataset.workspaceTab = tab;
      return link;
    }));
  }
  for (const link of navigation.children) {
    if (link.dataset.workspaceTab === activeTab) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  navigation.hidden = false;
  return navigation.querySelector('[aria-current="page"]')?.textContent;
}
