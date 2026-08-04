import random
import json
from datetime import timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.core.mail import send_mail
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.contrib.auth import authenticate, login, get_user_model
from django.contrib import messages

# Модельдерді импорттау
from .models import (
    Lesson, 
    LessonProgress, 
    UserActivity, 
    Question, 
    Choice, 
    HomeworkLesson, 
    HomeworkNotice
)

User = get_user_model()


def get_user_activity_data(user):
    """Қолданушының соңғы 5 апталық белсенділік күнтізбесін дайындайтын көмекші функция"""
    user_activities = UserActivity.objects.filter(user=user).values_list('date', flat=True)
    activities = {act_date for act_date in user_activities if act_date is not None}
    
    today = timezone.now().date()
    
    # base.html-дегі 7 қатарлы (апталық) Heatmap тор көзіне сәйкес келу үшін
    # аптаның басы мен аяғын дұрыс пішімдеу
    start_date = today - timedelta(days=34 + today.weekday()) 
    end_date = today + timedelta(days=(6 - today.weekday()))
    
    activity_data = []
    curr = start_date
    while curr <= end_date:
        activity_data.append({
            'date': curr,
            'is_active': curr in activities
        })
        curr += timedelta(days=1)
    return activity_data


@login_required
def group_progress(request):
    """Студенттердің сабақтар бойынша жинаған пайыздарын көрсету (Админдерсіз)"""
    
    # 1. Барлық сабақтар тізімі
    lessons = Lesson.objects.all().order_by('order')
    lesson_labels = [f"{lesson.order}-сабақ" for lesson in lessons]

    # 2. ЖҮЙЕДЕГІ СТУДЕНТТЕРДІ АЛУ (Админдерді сүзгіден өткізіп, алып тастаймыз 🚫)
    students = User.objects.filter(is_superuser=False)[:12] 
    
    student_scores_data = []
    total_group_score = 0
    completed_tests_count = 0

    for student in students:
        scores = []
        student_total = 0
        student_passed_lessons = 0
        
        for lesson in lessons:
            progress = LessonProgress.objects.filter(user=student, lesson_order=lesson.order).first()
            score = progress.best_score if progress else 0
            scores.append(score)
            
            if score > 0:
                student_total += score
                student_passed_lessons += 1
                completed_tests_count += 1
        
        # Әр студенттің жеке орташа пайызы
        student_avg = int(student_total / student_passed_lessons) if student_passed_lessons > 0 else 0
        total_group_score += student_avg

        student_scores_data.append({
            'name': student.first_name or student.username,
            'avatar_letter': (student.first_name[0] if student.first_name else student.username[0]).upper(),
            'current_order': getattr(student, 'current_lesson_order', 1),
            'avg_score': student_avg,
            'scores': scores  
        })

    # Топтың жалпы орташа көрсеткіші
    group_average = int(total_group_score / students.count()) if students.count() > 0 else 0

    # Sidebar үшін активтілік күнтізбесі
    activity_data = get_user_activity_data(request.user)

    return render(request, 'group_progress.html', {
        'lesson_labels': json.dumps(lesson_labels),
        'student_scores_data': student_scores_data,
        'group_average': group_average,
        'active_students_count': students.count(),
        'completed_tests_count': completed_tests_count,
        'activity_data': activity_data,
    })


@login_required
def lesson_list(request):
    """Сабақтар тізімі мен прогресс пайызын шығару"""
    activity_data = get_user_activity_data(request.user)
    
    lessons = Lesson.objects.all().order_by('order')
    total_count = lessons.count()
    
    # Қолданушының қазіргі нақты деңгейі (Бастапқыда 1 болады)
    current_order = getattr(request.user, 'current_lesson_order', 1)
    
    completed_count = LessonProgress.objects.filter(user=request.user, best_score__gte=70).count()
    progress_percent = int((completed_count / total_count) * 100) if total_count > 0 else 0
    
    # Қолданушыға қазір өту керек сабағын анықтау
    current_lesson = lessons.filter(order=current_order).first()
    if not current_lesson and total_count > 0:
        current_lesson = lessons.last()

    # Әр сабаққа студенттің ең үздік нәтижесін қосып шығу
    for lesson in lessons:
        progress = LessonProgress.objects.filter(user=request.user, lesson_order=lesson.order).first()
        lesson.best_score = progress.best_score if progress else None

    return render(request, 'lesson_list.html', {
        'lessons': lessons,
        'activity_data': activity_data,
        'progress_percent': progress_percent,
        'completed_count': completed_count,
        'total_count': total_count,
        'current_lesson_id': current_lesson.id if current_lesson else None
    })


@login_required
def homework_lessons_view(request):
    homework_list = HomeworkLesson.objects.all()
    active_notices = HomeworkNotice.objects.filter(is_active=True)
    random_notice = random.choice(active_notices) if active_notices.exists() else None
    
    context = {
        'homework_list': homework_list,
        'notice': random_notice
    }
    return render(request, 'homework.html', context)


@login_required
def check_test(request, lesson_id):
    """Тестті тексеру және 70%-дан асса келесі сабақты ашу логикасы"""
    if request.method == 'POST':
        lesson = get_object_or_404(Lesson, id=lesson_id)
        questions = lesson.questions.all()
        total_questions = questions.count()
        
        if total_questions == 0:
            return JsonResponse({'status': 'error', 'message': 'Бұл сабаққа тест қосылмаған!'}, status=400)

        correct_answers_count = 0
        for question in questions:
            selected_choice_id = request.POST.get(f'question_{question.id}')
            if selected_choice_id:
                try:
                    choice = Choice.objects.get(id=selected_choice_id, question=question)
                    if choice.is_correct:
                        correct_answers_count += 1
                except Choice.DoesNotExist:
                    continue

        score_percent = int((correct_answers_count / total_questions) * 100)

        # Прогресс жазбасын сақтау
        progress, created = LessonProgress.objects.get_or_create(
            user=request.user,
            lesson_order=lesson.order
        )
        
        if score_percent > progress.best_score:
            progress.best_score = score_percent
            progress.save()

        # 70% Шектік мәннен асқанда:
        if score_percent >= 70:
            today_date = timezone.now().date()
            
            activity_exists = UserActivity.objects.filter(user=request.user, date=today_date).exists()
            if not activity_exists:
                try:
                    UserActivity.objects.create(user=request.user, date=today_date)
                except Exception:
                    pass
            
            # Егер оқушы өзінің ең соңғы ашық деңгейіндегі сабақты сәтті тапсырса ғана деңгейін өсіреміз
            current_order = getattr(request.user, 'current_lesson_order', 1)
            if lesson.order == current_order:
                request.user.current_lesson_order = lesson.order + 1
                request.user.save(update_fields=['current_lesson_order'])
            
            return JsonResponse({
                'status': 'passed',
                'score': score_percent,
                'best_score': progress.best_score,
                'message': f'Құттықтаймыз! Сіз {score_percent}% жинап, тесттен өттіңіз.'
            })
        else:
            return JsonResponse({
                'status': 'failed',
                'score': score_percent,
                'message': f'Шектік мәннен өте алмадыңыз. Нәтижеңіз: {score_percent}%. (Кемінде 70% қажет)'
            })

    return JsonResponse({'status': 'error'}, status=400)


@login_required
def lesson_detail(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    current_order = getattr(request.user, 'current_lesson_order', 1)
    
    if lesson.order > current_order:
        return redirect('lesson_list')

    # Осы сабақтың прогресін алу
    progress = LessonProgress.objects.filter(user=request.user, lesson_order=lesson.order).first()
    best_score = progress.best_score if progress else 0

    # Sidebar үшін күнтізбе
    activity_data = get_user_activity_data(request.user)

    return render(request, 'lesson_detail.html', {
        'lesson': lesson,
        'best_score': best_score,
        'activity_data': activity_data,
    })


def signup_view(request):
    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')

        errors = {}

        if not first_name:
            errors['first_name'] = 'Name is empty'
        if not last_name:
            errors['last_name'] = 'Last name is empty'
        if not phone:
            errors['phone'] = 'Phone number is empty'
        if not email:
            errors['email'] = 'Email is empty'

        if not password:
            errors['password'] = 'Password is empty'
        elif len(password) < 6:
            errors['password'] = 'кемінде 6 белгі болуы керек' 

        if email and User.objects.filter(username=email, is_active=True).exists():
            errors['email'] = 'This email is already registered'

        if errors:
            return render(request, 'signup.html', {
                'errors': errors,
                'form_data': request.POST
            })

        otp = str(random.randint(100000, 999999))

        user, created = User.objects.get_or_create(
            username=email,
            defaults={
                'first_name': first_name,
                'last_name': last_name,
                'phone_number': phone,
                'is_active': False,
                'otp_code': otp
            }
        )

        user.set_password(password)
        user.otp_code = otp
        user.save()

        send_mail(
            subject='Растау коды',
            message=f'Сіздің тіркелуді растау кодыңыз: {otp}',
            from_email=None,  # DEFAULT_FROM_EMAIL қолданылады
            recipient_list=[email],
            fail_silently=False,
        )

        request.session['unverified_user_id'] = user.id
        return redirect('verify_otp')

    return render(request, 'signup.html')    


def login_view(request):
    if request.user.is_authenticated:
        return redirect('lesson_list')

    if request.method == 'POST':
        # HTML-дегі name="username" бойынша аламыз
        email = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        
        errors = {}

        # 1. Тексерулер
        if not email:
            errors['email'] = 'Gmail поштаңызды жазыңыз'
        elif not User.objects.filter(username=email).exists():
            errors['email'] = 'Бұл email жүйеде тіркелмеген'

        if not password:
            errors['password'] = 'Құпиясөзді енгізіңіз'

        # Егер бос өрістер немесе тіркелмеген email болса
        if errors:
            return render(request, 'login.html', {
                'errors': errors,
                'form_data': request.POST
            })

        # 2. Логин бар, енді парольды тексереміз
        user = authenticate(request, username=email, password=password)

        if user is not None:
            if user.is_active:
                login(request, user)
                return redirect('lesson_list')
            else:
                return render(request, 'login.html', {
                    'banner_error': 'Аккаунтыңыз белсендірілмеген! Поштаңызды растаңыз.',
                    'form_data': request.POST
                })
        else:
            # 🔴 Пароль немесе Email қате болғанда тікелей шаблонға жібереміз
            return render(request, 'login.html', {
                'banner_error': 'Email немесе құпия сөз қате!',
                'form_data': request.POST
            })

    return render(request, 'login.html')


def verify_otp_view(request):
    user_id = request.session.get('unverified_user_id')
    if not user_id:
        return redirect('signup')

    user = get_object_or_404(User, id=user_id)

    if request.method == 'POST':
        entered_otp = request.POST.get('otp')
        if user.otp_code == entered_otp:
            user.is_active = True
            user.is_verified = True
            user.otp_code = None  # Кодты пайдаланып болған соң өшіреміз
            user.save(update_fields=['is_active', 'is_verified', 'otp_code'])
            
            del request.session['unverified_user_id']
            login(request, user)
            
            return redirect('lesson_list')
            
        return render(request, 'verify_otp.html', {'error': 'Қате код!'})
            
    return render(request, 'verify_otp.html')