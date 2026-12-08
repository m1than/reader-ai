// WEB-KB FR-KBUI-10: "Download my knowledge" (ADR-0017; SRV-EXPORT FR-EXPORT-1). A plain link with a valueless `download`
// attribute: the browser downloads the archive, the page neither fetches nor keeps it (the failure cases are declared).
import { useT } from '../ui/i18n';
import en from './messages.en';

export function DownloadKnowledge() {
  const t = useT('kb', en);
  return (
    <div className="kb-download">
      <p>{t('download.note')}</p>
      <a href="/api/export" download>
        {t('download.link')}
      </a>
    </div>
  );
}
