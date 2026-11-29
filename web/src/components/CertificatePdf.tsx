// The certificate: a picture of its first page as a small sheet beside the download, opened large over the
// page in a modal dialog. The PDF itself is only downloaded, never shown in the browser's viewer.
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import type { Result } from '../api/client'
import { useService } from '../approach'

export function DownloadPdf({ claimId, primary = false }: { claimId: string; primary?: boolean }) {
  const { links } = useService()
  return (
    <a className={`button${primary ? ' button--primary' : ''}`} href={links.certificatePdf(claimId, true)} download>
      Download PDF
    </a>
  )
}

/** The sheet's foot: the certificate as a small sheet, its download, its view and the record's check. */
export function CertificateFoot({ result }: { result: Result }) {
  const { links } = useService()
  const record = result.record
  // One request serves the small sheet and the opened view; a missing picture leaves a sheet with lines.
  const [missing, setMissing] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const opener = useRef<Element | null>(null)

  if (!record) return <p className="cert__line">No record was issued for this result, so there is no certificate.</p>

  const picture = links.certificatePng(result.claim_id)
  const download = links.certificatePdf(result.claim_id, true)

  function open() {
    opener.current = document.activeElement
    dialog.current?.showModal()
  }

  function close() {
    dialog.current?.close()
  }

  return (
    <div className="cert">
      {missing ? (
        <span className="thumb">
          <span className="paper paper--lines" />
        </span>
      ) : (
        <button type="button" className="thumb" aria-label="View the certificate" onClick={open}>
          <span className="paper">
            <img src={picture} alt="" onError={() => setMissing(true)} />
          </span>
        </button>
      )}
      <div className="cert__main">
        <a className="button button--primary button--large" href={download} download>
          Download the certificate (PDF)
        </a>
        <p className="cert__links">
          {!missing && (
            <button type="button" onClick={open}>
              View the certificate
            </button>
          )}
          <Link to={`/verify?record=${encodeURIComponent(record.record_id)}`}>Check this record</Link>
        </p>
      </div>

      <dialog
        ref={dialog}
        className="viewer"
        aria-label={`Certificate ${record.record_id}`}
        onClose={() => {
          const back = opener.current
          if (back instanceof HTMLElement && back.isConnected) back.focus()
        }}
        onClick={(event) => {
          // A click beside the sheet (on the dialog's own ground) closes it.
          if (event.target === event.currentTarget) close()
        }}
      >
        <div className="viewer__bar">
          <p>Certificate · {record.record_id}</p>
          <a className="button button--primary" href={download} download>
            Download (PDF)
          </a>
          <button type="button" className="button" onClick={close}>
            Close
          </button>
        </div>
        {!missing && (
          <div className="paper viewer__sheet">
            <img src={picture} alt="The certificate, page 1" />
          </div>
        )}
      </dialog>
    </div>
  )
}
