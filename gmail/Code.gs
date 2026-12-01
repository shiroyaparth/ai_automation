// Google Apps Script: reads new Gmail, sends each email to your backend,
// and re-reminds you about URGENT emails you haven't opened yet.
// Setup: Project Settings -> Script properties -> APP_API_KEY = your key.
// Trigger: checkEmails, time-driven, every 2 minutes.

const BASE = "https://ai-automation-kekh.onrender.com";
const LABEL = "AI-processed";
const MAX_PER_RUN = 6;                  // stays under the 20/min rate limit
const REMIND_AFTER_MIN = [15, 30, 60];  // reminder schedule for unread urgent mail

function api_(path, payload) {
  const key = PropertiesService.getScriptProperties().getProperty("APP_API_KEY");
  return UrlFetchApp.fetch(BASE + path, {
    method: "post",
    contentType: "application/json",
    headers: { "X-API-Key": key },
    payload: JSON.stringify(payload),
    muteHttpExceptions: true,
  });
}

function checkEmails() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;      // skip if the previous run is still going
  try {
    const props = PropertiesService.getScriptProperties();
    const pending = JSON.parse(props.getProperty("pending") || "{}");
    const label = GmailApp.getUserLabelByName(LABEL) || GmailApp.createLabel(LABEL);

    // Unread, Primary tab, last day, not from you, not already processed
    const query = "in:inbox is:unread category:primary newer_than:1d -from:me -label:" + LABEL;
    const threads = GmailApp.search(query, 0, MAX_PER_RUN);

    for (const thread of threads) {
      const msg = thread.getMessages().pop();
      const link = "https://mail.google.com/mail/u/0/#inbox/" + thread.getId();
      const res = api_("/process-email", {
        message_id: msg.getId(),
        sender: msg.getFrom().substring(0, 300),
        subject: msg.getSubject().substring(0, 300),
        body: msg.getPlainBody().substring(0, 3000),
        link: link,
      });
      const code = res.getResponseCode();
      if (code === 200) {
        thread.addLabel(label);         // processed; the email stays unread for you
        const data = JSON.parse(res.getContentText());
        if (data.level === "urgent" && !data.duplicate) {
          pending[thread.getId()] = {
            count: 0,
            next: Date.now() + REMIND_AFTER_MIN[0] * 60000,
            sender: msg.getFrom().substring(0, 300),
            subject: msg.getSubject().substring(0, 300),
            link: link,
          };
        }
      } else if (code === 429) {
        break;                          // rate limited, retry next run
      } else {
        console.error("process-email failed: " + code);  // email stays unlabeled and retries
      }
      Utilities.sleep(1500);
    }

    // Reminders: only while the thread is still unread
    const now = Date.now();
    for (const id of Object.keys(pending)) {
      const p = pending[id];
      const thread = GmailApp.getThreadById(id);
      if (!thread || !thread.isUnread() || p.count >= REMIND_AFTER_MIN.length) {
        delete pending[id];
        continue;
      }
      if (now >= p.next) {
        p.count += 1;
        api_("/remind", { sender: p.sender, subject: p.subject, link: p.link, count: p.count });
        p.next = now + (REMIND_AFTER_MIN[p.count] || 0) * 60000;
      }
    }
    props.setProperty("pending", JSON.stringify(pending));
  } finally {
    lock.releaseLock();
  }
}
