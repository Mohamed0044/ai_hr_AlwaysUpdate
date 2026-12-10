import logging
import threading

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import close_old_connections
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from twilio.twiml.messaging_response import MessagingResponse
from twilio.request_validator import RequestValidator

from core.models import InterviewSession
from core.services import InterviewSessionService
from core.services.whatsapp import WhatsAppService, split_message

logger = logging.getLogger(__name__)


def build_twiml_reply(text: str) -> HttpResponse:
    response = MessagingResponse()
    for piece in split_message(text):
        response.message(piece)
    return HttpResponse(str(response), content_type="application/xml")


def run_pipeline_in_background(to_number: str, parsed) -> None:
    close_old_connections()
    try:
        reply_text = WhatsAppService.handle(parsed, from_number=to_number)
        WhatsAppService.send(to_number, reply_text)
    except Exception:
        logger.exception("Background WhatsApp job failed")
        try:
            WhatsAppService.send(
                to_number, "Sorry, the screening job failed. Please try again.",
            )
        except Exception:
            logger.exception("Could not send the failure notification")
    finally:
        close_old_connections()


def run_evaluation_in_background(session_id: int) -> None:
    close_old_connections()
    session = None
    try:
        session = InterviewSession.objects.select_related("candidate").get(pk=session_id)
        evaluation = InterviewSessionService.evaluate(session)
    except Exception:
        logger.exception("Background interview evaluation failed for session %s", session_id)
        if session is not None and session.hr_number:
            try:
                WhatsAppService.send(
                    session.hr_number,
                    f"Evaluation failed for {session.candidate.full_name}. Please retry through the interview API.",
                )
            except Exception:
                logger.exception("Could not send the evaluation failure notification")
    else:
        if session.hr_number:
            try:
                WhatsAppService.send(
                    session.hr_number, InterviewSessionService.format_evaluation_for_hr(evaluation)
                )
            except Exception:
                logger.exception("Evaluation saved, but HR notification failed for session %s", session_id)
    finally:
        close_old_connections()


@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):
    def get(self, request, *args, **kwargs):
        return HttpResponse("Twilio WhatsApp Webhook is working!")

    def post(self, request, *args, **kwargs):
        token = getattr(settings, "TWILIO_AUTH_TOKEN", "")
        signature = request.headers.get("X-Twilio-Signature", "")
        url = getattr(settings, "TWILIO_WEBHOOK_URL", "") or request.build_absolute_uri()
        if not getattr(settings, "TWILIO_WEBHOOK_URL", "") and request.headers.get("X-Forwarded-Proto") == "https":
            url = url.replace("http://", "https://", 1)
        if not token or not RequestValidator(token).validate(url, request.POST, signature):
            return HttpResponse("Invalid Twilio signature.", status=403)
        message_text = request.POST.get("Body", "")
        from_number = request.POST.get("From", "")
        if not from_number:
            return HttpResponse("Missing sender number.", status=400)
        session = InterviewSessionService.find_active_session(from_number)
        if session is not None:
            try:
                result = InterviewSessionService.record_reply(session, message_text)
            except (ValueError, ValidationError):
                return build_twiml_reply("Unable to record this answer. Please contact HR.")
            if result["finished"] and WhatsAppService.can_send():
                threading.Thread(
                    target=run_evaluation_in_background,
                    args=(session.pk,),
                    daemon=True,
                ).start()
            return build_twiml_reply(result["reply"])
        parsed = WhatsAppService.parse(message_text)
        if WhatsAppService.is_slow(parsed):
            if not from_number or not WhatsAppService.can_send():
                return build_twiml_reply(
                    "Running analysis requires Twilio sending configuration and a sender number."
                )
            threading.Thread(
                target=run_pipeline_in_background,
                args=(from_number, parsed),
                daemon=True,
            ).start()
            return build_twiml_reply(
                "Thanks! We are processing your request and will send the results shortly."
            )
        try:
            reply = WhatsAppService.handle(parsed, from_number=from_number)
        except (ValueError, ValidationError):
            reply = "Unable to process this request. Please check the candidate and job."
        return build_twiml_reply(reply)
