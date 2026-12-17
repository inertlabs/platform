import datetime
import json

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from helium.auth.tests.helpers import userhelper
from helium.common import errorcodes
from helium.common.tests.helpers import commonhelper
from helium.planner.models import Category
from helium.planner.tests.helpers import coursegrouphelper, coursehelper, categoryhelper, homeworkhelper


class TestCaseCategoryViews(APITestCase):
    def test_category_login_required(self):
        # GIVEN
        userhelper.given_a_user_exists()

        # WHEN
        responses = [
            self.client.get(reverse('planner_categories_list')),
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': '9999', 'course': '9999'})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': '9999', 'course': '9999'})),
            self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': '9999', 'pk': '9999'})),
            self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': '9999', 'pk': '9999'})),
            self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                       kwargs={'course_group': '9999', 'course': '9999', 'pk': '9999'}))
        ]

        # THEN
        commonhelper.verify_all_responses_have_status(self, responses, status.HTTP_401_UNAUTHORIZED)

    def test_get_categories(self):
        # GIVEN
        user1 = userhelper.given_a_user_exists()
        user2 = userhelper.given_a_user_exists_and_is_authenticated(self.client, username='user2',
                                                                    email='test2@email.com')
        course_group1 = coursegrouphelper.given_course_group_exists(user1)
        course_group2 = coursegrouphelper.given_course_group_exists(user2)
        course1 = coursehelper.given_course_exists(course_group1)
        course2 = coursehelper.given_course_exists(course_group2)
        course3 = coursehelper.given_course_exists(course_group2)
        categoryhelper.given_category_exists(course1)
        categoryhelper.given_category_exists(course2, title='Test Category 2')
        categoryhelper.given_category_exists(course3, title='Test Category 3')
        categoryhelper.given_category_exists(course3, title='Test Category 4')

        # WHEN
        response1 = self.client.get(reverse('planner_categories_list'))
        response2 = self.client.get(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': course_group2.pk, 'course': course3.pk}))

        # THEN
        self.assertEqual(response1.status_code, status.HTTP_200_OK)
        self.assertEqual(response2.status_code, status.HTTP_200_OK)
        self.assertEqual(Category.objects.count(), 4)
        self.assertEqual(len(response1.data), 3)
        self.assertEqual(len(response2.data), 2)

    def test_create_category(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)

        # WHEN
        data = {
            'title': 'some title',
            'weight': 25,
            'color': '#7bd148',
            # Read-only fields, unused in the POST but used in the validation of this dict afterward
            'average_grade': -1,
            'grade_by_weight': 0,
            'trend': None
        }
        response = self.client.post(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': course_group.pk, 'course': course.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Category.objects.count(), 1)
        category = Category.objects.get(pk=response.data['id'])
        categoryhelper.verify_category_matches_data(self, category, data)
        categoryhelper.verify_category_matches_data(self, category, response.data)

    def test_create_category_exceeds_weight_course_100_fails(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        categoryhelper.given_category_exists(course, weight=25)
        categoryhelper.given_category_exists(course, title='Test Category 2', weight=25)
        categoryhelper.given_category_exists(course, title='Test Category 3', weight=25)
        categoryhelper.given_category_exists(course, title='Test Category 4', weight=25)

        # WHEN
        data = {
            'title': 'some title',
            'weight': 0.0000000001,
            'color': '#7bd148'
        }
        response = self.client.post(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': course_group.pk, 'course': course.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('weight', response.data)
        self.assertEqual(Category.objects.count(), 4)

    def test_num_homework_counts_each_occurrence_of_a_repeating_homework(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        category = categoryhelper.given_category_exists(course)
        homeworkhelper.given_single_and_repeating_homework_exist(course, category=category)

        # WHEN
        listed = self.client.get(reverse('planner_categories_list'))
        detail = self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                         kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                 'pk': category.pk}))

        # THEN
        self.assertEqual(next(item for item in listed.data if item['id'] == category.pk)['num_homework'], 7)
        self.assertEqual(detail.data['num_homework'], 7)

    def test_get_category_by_id(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)
        homeworkhelper.given_homework_exists(course, category=category)
        homeworkhelper.given_homework_exists(course, completed=True, category=category)
        homeworkhelper.given_homework_exists(course, completed=True, current_grade='25/30', category=category)

        # WHEN
        response = self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                           kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                   'pk': category.pk}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        category.refresh_from_db()
        categoryhelper.verify_category_matches_data(self, category, response.data)
        self.assertEqual(response.data['num_homework'], 3)
        self.assertEqual(response.data['num_homework_graded'], 1)

    def test_update_category_by_id(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)
        self.assertEqual(category.title, '📊 Test Category 1')

        # WHEN
        data = {
            'title': 'some title',
            'weight': '25.00',
            'color': '#7bd148'
        }
        response = self.client.put(
            reverse('planner_coursegroups_courses_categories_detail',
                    kwargs={'course_group': course_group.pk, 'course': course.pk, 'pk': category.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, response.data | data)
        category.refresh_from_db()
        categoryhelper.verify_category_matches_data(self, category, response.data)

    def test_update_category_exceeds_weight_course_100_fails(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        categoryhelper.given_category_exists(course, weight=25)
        categoryhelper.given_category_exists(course, title='Test Category 2', weight=25)
        categoryhelper.given_category_exists(course, title='Test Category 3', weight=25)
        category = categoryhelper.given_category_exists(course, title='Test Category 4', weight=25)

        # WHEN
        data = {
            'title': 'some title',
            'weight': 25.0000000001,
            'color': '#7bd148'
        }
        response = self.client.put(
            reverse('planner_coursegroups_courses_categories_detail',
                    kwargs={'course_group': course_group.pk, 'course': course.pk, 'pk': category.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('weight', response.data)

    def test_delete_category_by_id(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)

        # WHEN
        response = self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                              kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                      'pk': category.pk}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())

        # Ensure "Uncategorized" was recreated
        categories = Category.objects.all()
        self.assertTrue(len(categories), 1)
        self.assertEqual(categories[0].title, 'Uncategorized')

    def test_error_on_object_owned_by_another_user(self):
        # GIVEN
        user1 = userhelper.given_a_user_exists()
        user2 = userhelper.given_a_user_exists_and_is_authenticated(self.client, username='user2',
                                                                    email='test2@email.com')
        course_group1 = coursegrouphelper.given_course_group_exists(user1)
        course_group2 = coursegrouphelper.given_course_group_exists(user2)
        course1 = coursehelper.given_course_exists(course_group1)
        coursehelper.given_course_exists(course_group2)
        category = categoryhelper.given_category_exists(course1)

        # WHEN
        responses = [
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': course_group1.pk, 'course': course1.pk})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': course_group1.pk, 'course': course1.pk})),
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': course_group2.pk, 'course': course1.pk})),
            self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': course_group1.pk, 'course': course1.pk,
                                            'pk': category.pk})),
            self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': course_group1.pk, 'course': course1.pk,
                                            'pk': category.pk})),
            self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                       kwargs={'course_group': course_group1.pk, 'course': course1.pk,
                                               'pk': category.pk}))
        ]

        # THEN
        self.assertTrue(Category.objects.filter(pk=category.pk, course__course_group__user_id=user1.pk).exists())
        commonhelper.verify_all_responses_have_status(self, responses, status.HTTP_404_NOT_FOUND)

    def test_update_read_only_field_does_nothing(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course1 = coursehelper.given_course_exists(course_group)
        course2 = coursehelper.given_course_exists(course_group)
        category = categoryhelper.given_category_exists(course2)
        average_grade = category.average_grade
        grade_by_weight = category.grade_by_weight
        trend = category.trend

        # WHEN
        data = {
            'average_grade': 23,
            'grade_by_weight': 56,
            'trend': 1.5,
            'course': course1.pk,
            # Intentionally NOT changing these value
            'title': category.title,
            'weight': category.weight,
            'color': category.color
        }
        response = self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                           kwargs={'course_group': course_group.pk, 'course': course2.pk,
                                                   'pk': category.pk}),
                                   json.dumps(data), content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        category.refresh_from_db()
        self.assertEqual(category.average_grade, average_grade)
        self.assertEqual(category.grade_by_weight, grade_by_weight)
        self.assertEqual(category.trend, trend)
        self.assertEqual(category.course.pk, course2.pk)

    def test_create_bad_data(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)

        # WHEN
        data = {
            'color': 'invalid-hex',
        }
        response = self.client.post(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': course_group.pk, 'course': course.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('color', response.data)
        self.assertEqual(Category.objects.count(), 0)

    def test_update_bad_data(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)

        # WHEN
        data = {
            'color': 'invalid-hex'
        }
        response = self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                           kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                   'pk': category.pk}),
                                   json.dumps(data), content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('color', response.data)

    def test_not_found(self):
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)

        responses = [
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': '9999', 'course': '9999'})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': course_group.pk, 'course': '9999'})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': '9999', 'course': course.pk})),
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': course_group.pk, 'course': '9999'})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': course_group.pk, 'course': '9999'})),
            self.client.get(reverse('planner_coursegroups_courses_categories_list',
                                    kwargs={'course_group': '9999', 'course': course.pk})),
            self.client.post(reverse('planner_coursegroups_courses_categories_list',
                                     kwargs={'course_group': '9999', 'course': course.pk})),
            self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': course_group.pk, 'course': '9999', 'pk': '9999'})),
            self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': course_group.pk, 'course': '9999', 'pk': '9999'})),
            self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                       kwargs={'course_group': course_group.pk, 'course': '9999', 'pk': '9999'})),
            self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': course.pk, 'pk': '9999'})),
            self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': course.pk, 'pk': '9999'})),
            self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                       kwargs={'course_group': '9999', 'course': course.pk, 'pk': '9999'})),
            self.client.get(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': '9999', 'pk': category.pk})),
            self.client.put(reverse('planner_coursegroups_courses_categories_detail',
                                    kwargs={'course_group': '9999', 'course': '9999', 'pk': category.pk})),
            self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                       kwargs={'course_group': '9999', 'course': '9999', 'pk': category.pk}))
        ]

        commonhelper.verify_responses_hide_other_users_data(self, responses)

    def test_create_category_title_already_exists(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category = coursehelper.given_course_with_category_exists(user)

        # WHEN
        data = {
            'title': category.title,
            'weight': 25,
            'color': '#7bd148'
        }
        response = self.client.post(
            reverse('planner_coursegroups_courses_categories_list',
                    kwargs={'course_group': course_group.pk, 'course': course.pk}),
            json.dumps(data),
            content_type='application/json')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('class already has a category named', response.data['title'][0]['message'])
        self.assertEqual(Category.objects.count(), 1)

    def test_updated_at_filter(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category1 = coursehelper.given_course_with_category_exists(user)
        category2 = categoryhelper.given_category_exists(course, title='Test Category 2')
        category3 = categoryhelper.given_category_exists(course, title='Test Category 3')

        # Manually set updated_at to different times
        old_time = datetime.datetime(2020, 1, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
        recent_time = datetime.datetime(2025, 1, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
        Category.objects.filter(pk=category1.pk).update(updated_at=old_time)
        Category.objects.filter(pk=category2.pk).update(updated_at=recent_time)
        Category.objects.filter(pk=category3.pk).update(updated_at=recent_time)

        # WHEN
        filter_time = '2024-01-01T00:00:00'
        response = self.client.get(
            reverse('planner_categories_list') + f'?updated_at__gte={filter_time}')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        returned_ids = {item['id'] for item in response.data}
        self.assertIn(category2.pk, returned_ids)
        self.assertIn(category3.pk, returned_ids)
        self.assertNotIn(category1.pk, returned_ids)

    def test_delete_uncategorized_fails(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        uncategorized = Category.objects.get_uncategorized(course.pk)

        # WHEN
        response = self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                              kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                      'pk': uncategorized.pk}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Uncategorized', str(response.data))
        self.assertTrue(Category.objects.filter(pk=uncategorized.pk).exists())

    def test_delete_category_moves_homework_to_uncategorized(self):
        # GIVEN
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group, course, category1 = coursehelper.given_course_with_category_exists(user)
        categoryhelper.given_category_exists(course, title='Test Category 2')
        hw = homeworkhelper.given_homework_exists(course, category=category1)

        # WHEN
        response = self.client.delete(reverse('planner_coursegroups_courses_categories_detail',
                                              kwargs={'course_group': course_group.pk, 'course': course.pk,
                                                      'pk': category1.pk}))

        # THEN
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Category.objects.filter(pk=category1.pk).exists())
        hw.refresh_from_db()
        self.assertEqual(hw.category.title, 'Uncategorized')

    def test_filter_id_cannot_access_other_users_data(self):
        # GIVEN
        user1 = userhelper.given_a_user_exists()
        userhelper.given_a_user_exists_and_is_authenticated(self.client, username='user2', email='test2@email.com')
        course_group, course, category = coursehelper.given_course_with_category_exists(user1)

        # WHEN
        response = self.client.get(reverse('planner_categories_list') + f'?id={category.pk}')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    def test_rename_uncategorized_is_refused(self):
        # GIVEN
        course_group, course, uncategorized = self._given_uncategorized()

        # WHEN
        response = self._put_uncategorized(course_group, course, uncategorized, title='Misc')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['title'][0]['code'], errorcodes.UNCATEGORIZED_NOT_RENAMABLE)
        uncategorized.refresh_from_db()
        self.assertEqual(uncategorized.title, 'Uncategorized')

    def test_setting_weight_on_zero_weight_uncategorized_is_refused(self):
        # GIVEN
        course_group, course, uncategorized = self._given_uncategorized(weight=0)

        # WHEN
        response = self._put_uncategorized(course_group, course, uncategorized, weight='20.00')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['weight'][0]['code'], errorcodes.UNCATEGORIZED_WEIGHT_LOCKED)
        uncategorized.refresh_from_db()
        self.assertEqual(float(uncategorized.weight), 0)

    def test_legacy_uncategorized_weight_may_stay_or_go_to_zero_but_not_change(self):
        # GIVEN
        course_group, course, uncategorized = self._given_uncategorized(weight=30)

        # WHEN
        keep_response = self._put_uncategorized(course_group, course, uncategorized, weight='30.00')
        change_response = self._put_uncategorized(course_group, course, uncategorized, weight='40.00')
        uncategorized.refresh_from_db()
        weight_after_change = float(uncategorized.weight)
        zero_response = self._put_uncategorized(course_group, course, uncategorized, weight='0.00')

        # THEN
        self.assertEqual(keep_response.status_code, status.HTTP_200_OK)
        self.assertEqual(change_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(change_response.data['weight'][0]['code'], errorcodes.UNCATEGORIZED_WEIGHT_LOCKED)
        self.assertEqual(weight_after_change, 30)
        self.assertEqual(zero_response.status_code, status.HTTP_200_OK)
        uncategorized.refresh_from_db()
        self.assertEqual(float(uncategorized.weight), 0)

    def test_update_uncategorized_color_succeeds(self):
        # GIVEN
        course_group, course, uncategorized = self._given_uncategorized(weight=0)

        # WHEN
        response = self._put_uncategorized(course_group, course, uncategorized, color='#7bd148')

        # THEN
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        uncategorized.refresh_from_db()
        self.assertEqual(uncategorized.color, '#7bd148')
        self.assertEqual(uncategorized.title, 'Uncategorized')

    def _given_uncategorized(self, weight=None):
        user = userhelper.given_a_user_exists_and_is_authenticated(self.client)
        course_group = coursegrouphelper.given_course_group_exists(user)
        course = coursehelper.given_course_exists(course_group)
        uncategorized = Category.objects.get_uncategorized(course.pk)
        if weight is not None:
            Category.objects.filter(pk=uncategorized.pk).update(weight=weight)
            uncategorized.refresh_from_db()
        return course_group, course, uncategorized

    def _put_uncategorized(self, course_group, course, uncategorized, title='Uncategorized', weight=None, color=None):
        data = {
            'title': title,
            'weight': str(uncategorized.weight if weight is None else weight),
            'color': color or uncategorized.color,
        }
        return self.client.put(
            reverse('planner_coursegroups_courses_categories_detail',
                    kwargs={'course_group': course_group.pk, 'course': course.pk, 'pk': uncategorized.pk}),
            json.dumps(data),
            content_type='application/json')
