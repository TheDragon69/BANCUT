import { useLayoutEffect, useRef } from 'react';
import { useI18n } from '../i18n';

interface Props {
  target: 'all' | { title: string };
  onDecision: (confirmed: boolean) => void;
}

export default function DeleteDialog({ target, onDecision }: Props) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);

  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  return (
    <dialog ref={dialog} className="delete-dialog" aria-labelledby="delete-title"
      aria-describedby="delete-message" onCancel={() => onDecision(false)}>
      <h2 id="delete-title">{t('common.attention')}</h2>
      <div id="delete-message">
        <p>{target === 'all' ? t('library.confirmCleanup') : t('settings.confirmDelete', { name: target.title })}</p>
        <p className="muted">{t(target === 'all' ? 'library.cleanupDetails' : 'settings.deleteDetails')}</p>
      </div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={() => onDecision(false)}>{t('common.cancel')}</button>
        <button type="button" className="btn danger" onClick={() => onDecision(true)}>{t('common.confirm')}</button>
      </div>
    </dialog>
  );
}
