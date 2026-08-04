from django.db import models

from django.contrib.auth.models import AbstractUser
from django.conf import settings # Осыны пайдаланамыз

class HomeworkNotice(models.Model):
    text = models.TextField(verbose_name="Ескерту немесе мотивациялық мәтін")
    is_active = models.BooleanField(default=True, verbose_name="Белсенді ме?")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Үй жұмысы ескертуі"
        verbose_name_plural = "Үй жұмысы ескертулері"

    def __str__(self):
        return self.text[:50] + "..." if len(self.text) > 50 else self.text

class HomeworkLesson(models.Model):
    title = models.CharField(max_length=255, verbose_name="Үй жұмысының тақырыбы")
    order = models.PositiveBigIntegerField(default=1, verbose_name="Сабақ реті (Реттік саны)")
    
    # 🎥 URLField-ті TextField-ке ауыстырдық, нұсқаулықты сақтадық:
    video_iframe = models.TextField(
        verbose_name="YouTube IFrame коды", 
        help_text=(
            "МАҢЫЗДЫ НҰСҚАУЛЫҚ: "
            "1. id='player' қосуды уақытша ұмытпаңыз. "
            "2. Скрипттер дұрыс істеуі үшін ?enablejsapi=1 параметрін сілтемеге қосыңыз."
        ),
        blank=True, 
        null=True
    )
    created_at = models.DateField(auto_now_add=True, verbose_name="Құрылған уақытты")

    class Meta:
        verbose_name = "Үй жұмысы видеосы"
        verbose_name_plural = "Үй жұмысы видеолары"
        ordering = ['order']
    
    def __str__(self):
        return f"{self.order}-сабақ: {self.title}"

class UserActivity(models.Model):
    # 'get_user_model()' орнына тікелей settings.AUTH_USER_MODEL қолдану 
    # импорттау кезіндегі қателердің (circular import) алдын алады
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE
    )
    date = models.DateField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'date')

    def __str__(self):
        return f"{self.user} - {self.date}"



class User(AbstractUser):
    # Аты-жөні стандартты түрде Django-да бар (first_name, last_name)
    phone_number = models.CharField(max_length=15, verbose_name="Телефон нөмірі")
    is_verified = models.BooleanField(default=False, verbose_name="Расталған ба?")
    otp_code = models.CharField(max_length=6, blank=True, null=True)
    # Қолданушының рұқсаты бар ең соңғы сабақтың реттік нөмірі
    current_lesson_order = models.PositiveIntegerField(default=1, verbose_name="Ашық сабақ реті")

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.username})"

class Lesson(models.Model):
    title = models.CharField(max_length=255, verbose_name="Сабақ тақырыбы")
    
    # help_text арқылы админкада нұсқаулық шығарамыз
    video_iframe = models.TextField(
        verbose_name="YouTube IFrame коды", 
        help_text=(
            "МАҢЫЗДЫ НҰСҚАУЛЫҚ:"
            "1. <b>id='player'</b>"
            "2. ?enablejsapi=1"
        )
    )
    
    order = models.PositiveIntegerField(unique=True, verbose_name="Сабақ реті")

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"{self.order}-сабақ: {self.title}"

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"{self.order}-сабақ: {self.title}"
    

class LessonProgress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    lesson_order = models.IntegerField()
    best_score = models.IntegerField(default=0) 
    date_completed = models.DateField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'lesson_order')


class Question(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name='questions')
    text = models.TextField("Сұрақ мәтіні")

    def __str__(self):
        return f"{self.lesson.title} - {self.text[:30]}"

class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='choices')
    text = models.CharField("Жауап нұсқасы", max_length=255)
    is_correct = models.BooleanField("Дұрыс нұсқа", default=False)

    def __str__(self):
        return self.text

